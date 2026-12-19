import re
import time
import uuid
from pathlib import Path

from .agents.planner import Planner
from .agents.executor import Executor
from .agents.verifier import Verifier
from .agents.replanner import Replanner
from .config import get_settings
from .memory import append_lesson, top_lessons
from .metrics import tracker
from .safety import STOP, check_stop
from .sandbox.local_x11 import LocalX11Sandbox
from .browser import Browser
from .sensors import snapshot_workspace, compute_sensor_report
from .skills import ensure_seed_skills
from .state import AgentState, Event, AgentStatus, StepStatus, PlanStep, ToolTier
from .telemetry import Tracer

MAX_STEPS = 24
MAX_REPLANS = 3
MAX_VERIFY_RETRIES_PER_STEP = 1
MAX_HANDOFFS = 20

_OPEN_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start|run)\s+(?:the\s+|a\s+|my\s+)?(?P<app>[a-z0-9 _.-]+?)"
    r"(?:\s+(?:app|application|program))?\s*[.!]?\s*$",
    re.IGNORECASE,
)


_COMPOUND_WORDS = {"and", "then", "calculate", "type", "write", "create", "press", "click", "make", "save", "delete"}


def _fast_open_app(task: str) -> str | None:
    """Return a known app key when the task is a pure single 'open X' intent."""
    match = _OPEN_RE.match(task or "")
    if not match:
        return None
    candidate = match.group("app").strip().lower()
    words = candidate.split()
    if any(word in _COMPOUND_WORDS for word in words) or len(words) > 3:
        return None
    try:
        from .tools import APP_COMMANDS
    except Exception:
        return None
    if candidate in APP_COMMANDS:
        return candidate
    for name in APP_COMMANDS:
        if name in candidate:
            return name
    return None


class Orchestrator:
    def __init__(self, sandbox=None, browser=None, planner=None, executor=None, verifier=None, replanner=None, event_callback=None):
        ensure_seed_skills()
        self.sandbox = sandbox or LocalX11Sandbox()
        self.browser = browser or Browser()
        self.planner = planner or Planner()
        self.executor = executor or Executor()
        self.verifier = verifier or Verifier()
        self.replanner = replanner or Replanner()
        self.event_callback = event_callback
        self.state = None
        self.tracer = None
        self.start_time = time.monotonic()

    def emit(self, role: str, tag: str, message: str, data: dict | None = None) -> None:
        if not self.state:
            return
        summary = tracker.summary()["run"]
        merged = dict(data or {})
        merged.setdefault("cost_usd", round(summary["cost_usd"], 6))
        merged.setdefault("cost_inr", round(summary["cost_inr"], 6))
        merged.setdefault("cached_tokens", summary["cached_tokens"])
        merged.setdefault("reasoning_tokens", summary["reasoning_tokens"])
        merged.setdefault("avg_latency_ms", summary["avg_latency_ms"])
        merged.setdefault("is_local", summary.get("is_local", False))
        event = Event(
            type="event",
            role=role,
            tag=tag,
            step=self.state.current_step,
            replan_count=self.state.replan_count,
            message=message,
            elapsed_s=round(time.monotonic() - self.start_time, 3),
            prompt_tokens=summary["prompt_tokens"],
            completion_tokens=summary["completion_tokens"],
            model=get_settings().llm_model,
            data=merged,
        )
        self.state.events.append(event)
        if self.tracer is not None:
            self.tracer.span(tag, {"role": role, "message": message[:200]})
        if self.event_callback:
            self.event_callback(event)

    def run(self, task: str) -> AgentState:
        return self.run_task(task)

    def _run_fast_open(self, app: str) -> AgentState:
        """Fast-path: launch a known app directly (no LLM round-trips)."""
        from .tools import launch_app
        step = PlanStep(id="1", description=f"Open the {app}", verify_criteria=f"{app} is running", tool_tier=ToolTier.gui)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Opening {app}", {"step_id": "1", "status": "ACTIVE"})
        result = launch_app(app, wait=0.6)
        self.state.steps_used = 1
        if result.get("ok"):
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"Launched {app}: {result.get('output', '')}", {"verdict": "PASS", "step_id": "1", "status": "PASS"})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("VERIFIER", "VERIFIER", result.get("output", "launch failed"), {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        append_lesson(f"Opened {app}")
        return self.state

    def run_task(self, task: str) -> AgentState:
        STOP.clear()
        tracker.reset_run()
        self.start_time = time.monotonic()
        run_id = uuid.uuid4().hex[:12]
        self.state = AgentState(task=task, run_id=run_id)
        self.tracer = Tracer(run_id)
        fast_app = _fast_open_app(task)
        if fast_app is not None:
            return self._run_fast_open(fast_app)
        self.emit("PLANNER", "PLANNER", "Planning task")
        try:
            check_stop()
            lessons = top_lessons(task)
            self.state.plan = self.planner.plan(task, lessons)
            self.emit("PLANNER", "PLAN", "Plan created", {"steps": [s.model_dump() for s in self.state.plan]})
        except Exception as exc:
            self.state.status = AgentStatus.failure
            self.emit("PLANNER", "SENSOR", f"Planning failed: {exc}")
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
            return self.state

        while self.state.current_step < len(self.state.plan) and self.state.steps_used < MAX_STEPS:
            check_stop()
            step = self.state.plan[self.state.current_step]
            step.status = StepStatus.active
            self.emit("EXECUTOR", "EXECUTOR", f"Executing {step.description}", {"step_id": step.id, "status": "ACTIVE"})
            before_files = snapshot_workspace(Path.home() / "Desktop")
            before_files.update(snapshot_workspace(Path.home() / "Downloads"))
            need_screen = str(getattr(step.tool_tier, "value", step.tool_tier)) != "shell"
            before_screen = None
            if need_screen:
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
                    self.emit("SYSTEM", "STATUS", "Task STOPPED", {"status": "STOPPED"})
                    return self.state
                raise

            self.state.steps_used += 1
            after_files = snapshot_workspace(Path.home() / "Desktop")
            after_files.update(snapshot_workspace(Path.home() / "Downloads"))
            after_screen = None
            if need_screen:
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
            # Attach zoomed click-verification crops when a verified GUI click ran.
            for r in execution["calls"]:
                if r["name"] == "gui_click":
                    res = r.get("result", {})
                    if res.get("before"):
                        sensor.click_crop_before = res["before"]
                    if res.get("after"):
                        sensor.click_crop_after = res["after"]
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
                    self.emit("REPLANNER", "REPLANNER", "Maximum replans reached; honest failure", {"evidence": verdict.evidence, "step_id": step.id, "status": "FAIL"})
                    self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
                    append_lesson(f"{step.description}: {verdict.evidence}")
                    return self.state
                check_stop()
                root_cause, revised = self.replanner.replan(task, step, verdict.evidence, sensor, self.state.plan[self.state.current_step + 1:])
                self.state.replan_count += 1
                self.state.lessons_this_run.append(root_cause)
                step.status = StepStatus.replanned
                self.state.plan = self.state.plan[:self.state.current_step] + revised
                append_lesson(root_cause)
                self.emit("REPLANNER", "REPLANNER", root_cause, {"step_id": step.id, "status": "REPLANNED"})
                continue

            step.status = StepStatus.pass_
            self.state.current_step += 1
            self.emit("VERIFIER", "VERIFIER", verdict.evidence, {"verdict": verdict.verdict, "step_id": step.id, "status": "PASS"})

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
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            self.state.status = AgentStatus.failure
            self.emit("VERIFIER", "VERIFIER", "Final goal audit FAIL", {"verdict": "FAIL", "evidence": final.evidence})
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        append_lesson(f"Task summary: {task}")
        return self.state
