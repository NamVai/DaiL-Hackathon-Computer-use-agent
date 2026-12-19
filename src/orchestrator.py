import time
from pathlib import Path

from .agents.planner import Planner
from .agents.executor import Executor
from .agents.verifier import Verifier
from .agents.replanner import Replanner
from .memory import append_lesson, top_lessons
from .safety import STOP, check_stop
from .sandbox.local_x11 import LocalX11Sandbox
from .browser import Browser
from .sensors import snapshot_workspace, compute_sensor_report
from .state import AgentState, Event, AgentStatus, StepStatus

MAX_STEPS = 24
MAX_REPLANS = 3
MAX_VERIFY_RETRIES_PER_STEP = 2
MAX_HANDOFFS = 20


class Orchestrator:
    def __init__(self, sandbox=None, browser=None, planner=None, executor=None, verifier=None, replanner=None, event_callback=None):
        self.sandbox = sandbox or LocalX11Sandbox()
        self.browser = browser or Browser()
        self.planner = planner or Planner()
        self.executor = executor or Executor()
        self.verifier = verifier or Verifier()
        self.replanner = replanner or Replanner()
        self.event_callback = event_callback
        self.state = None
        self.start_time = time.monotonic()

    def emit(self, role: str, tag: str, message: str, data: dict | None = None) -> None:
        if not self.state:
            return
        event = Event(
            type="event",
            role=role,
            tag=tag,
            step=self.state.current_step,
            replan_count=self.state.replan_count,
            message=message,
            elapsed_s=round(time.monotonic() - self.start_time, 3),
            prompt_tokens=self.state.prompt_tokens,
            completion_tokens=self.state.completion_tokens,
            model="",
            data=data or {},
        )
        self.state.events.append(event)
        if self.event_callback:
            self.event_callback(event)

    def run(self, task: str) -> AgentState:
        return self.run_task(task)

    def run_task(self, task: str) -> AgentState:
        STOP.clear()
        self.start_time = time.monotonic()
        self.state = AgentState(task=task)
        self.emit("PLANNER", "PLANNER", "Planning task")
        try:
            check_stop()
            lessons = top_lessons(task)
            self.state.plan = self.planner.plan(task, lessons)
        except Exception as exc:
            self.state.status = AgentStatus.failure
            self.emit("PLANNER", "SENSOR", f"Planning failed: {exc}")
            return self.state

        while self.state.current_step < len(self.state.plan) and self.state.steps_used < MAX_STEPS:
            check_stop()
            step = self.state.plan[self.state.current_step]
            step.status = StepStatus.active
            self.emit("EXECUTOR", "EXECUTOR", f"Executing {step.description}", {"step_id": step.id})
            before_files = snapshot_workspace(Path.home() / "Desktop")
            before_files.update(snapshot_workspace(Path.home() / "Downloads"))
            before_screen = None
            try:
                before_screen = self.sandbox.take_screenshot()
            except Exception:
                pass

            try:
                check_stop()
                execution = self.executor.execute(step, self.state, self.sandbox, self.browser)
            except RuntimeError as exc:
                if str(exc) == "STOP":
                    self.state.status = AgentStatus.stopped
                    return self.state
                raise

            self.state.steps_used += 1
            after_files = snapshot_workspace(Path.home() / "Desktop")
            after_files.update(snapshot_workspace(Path.home() / "Downloads"))
            after_screen = None
            try:
                after_screen = self.sandbox.take_screenshot()
            except Exception:
                pass

            sensor = compute_sensor_report(
                before_files,
                after_files,
                before_screen,
                after_screen,
                exit_code=1 if any(r["result"].get("error_code") == "EXIT_NONZERO" for r in execution["calls"]) else None,
                stderr="\n".join(str(r["result"].get("output", "")) for r in execution["calls"]),
            )
            self.emit("SENSOR", "SENSOR", "Sensor report", sensor.model_dump())

            call_signature = tuple((r["name"], r["result"].get("summary", ""), r["result"].get("output", "")) for r in execution["calls"])
            if not hasattr(self, "_last_signature"):
                self._last_signature = None
                self._repeat_count = 0
            if call_signature == self._last_signature:
                self._repeat_count += 1
            else:
                self._last_signature = call_signature
                self._repeat_count = 1
            stalled = self._repeat_count >= 3
            should_replan = stalled or (bool(sensor.flags) and ("EXIT_NONZERO" in sensor.flags or "ERROR_PATTERN" in sensor.flags))
            retries = 0
            verdict = None
            while retries <= MAX_VERIFY_RETRIES_PER_STEP:
                check_stop()
                verdict = self.verifier.verify(step.verify_criteria, self.sandbox, self.browser, sensor, task)
                if verdict.verdict == "PASS":
                    break
                retries += 1
            if should_replan or verdict.verdict != "PASS":
                if self.state.replan_count >= MAX_REPLANS:
                    step.status = StepStatus.fail
                    self.state.status = AgentStatus.failure
                    self.emit("REPLANNER", "REPLANNER", "Maximum replans reached; honest failure", {"evidence": verdict.evidence})
                    append_lesson(f"{step.description}: {verdict.evidence}")
                    return self.state
                check_stop()
                root_cause, revised = self.replanner.replan(task, step, verdict.evidence, sensor, self.state.plan[self.state.current_step + 1:])
                self.state.replan_count += 1
                self.state.lessons_this_run.append(root_cause)
                step.status = StepStatus.replanned
                self.state.plan = self.state.plan[:self.state.current_step] + revised
                append_lesson(root_cause)
                self.emit("REPLANNER", "REPLANNER", root_cause)
                continue

            step.status = StepStatus.pass_
            self.state.current_step += 1
            self.emit("VERIFIER", "VERIFIER", verdict.evidence, {"verdict": verdict.verdict})

        final = self.verifier.verify(
            f"The original user task is fully completed: {task}",
            self.sandbox,
            self.browser,
            compute_sensor_report({}, {}, None, None),
            task,
        )
        if final.verdict == "PASS":
            self.state.status = AgentStatus.success
            self.emit("VERIFIER", "VERIFIER", "Final goal audit PASS", {"verdict": "PASS", "evidence": final.evidence})
        else:
            self.state.status = AgentStatus.failure
            self.emit("VERIFIER", "VERIFIER", "Final goal audit FAIL", {"verdict": "FAIL", "evidence": final.evidence})
        append_lesson(f"Task summary: {task}")
        return self.state
