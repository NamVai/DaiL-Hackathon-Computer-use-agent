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
from .session import session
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


_STRIP_PREFIX_RE = re.compile(
    r"^(?:and|then|please|now|ok|okay|so|what(?:'s| is)|can you|could you|calculate|compute|eval|type|enter)\b[\s,:]*",
    re.IGNORECASE,
)
_EXPR_BODY_RE = re.compile(r"^[-+*/()0-9.\s]+$")
_NUM_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1000, "million": 1000000,
}
_OP_WORDS = {
    "plus": "+", "add": "+", "minus": "-", "subtract": "-",
    "times": "*", "multiply": "*", "multiplied": "*",
    "divide": "/", "divided": "/", "over": "/",
}


def _parse_arithmetic(task: str) -> str | None:
    """Return a normalized arithmetic expression (e.g. 'and calculate five + 10' -> '5 + 10')."""
    if not task:
        return None
    s = task.strip()
    for _ in range(4):
        m = _STRIP_PREFIX_RE.match(s)
        if not m:
            break
        s = s[m.end():].strip()
    s = re.sub(r"\bdivided by\b", "/", s, flags=re.IGNORECASE)
    s = re.sub(r"\bmultiplied by\b", "*", s, flags=re.IGNORECASE)
    tokens = []
    for tok in s.split():
        low = tok.lower().strip("?.,!")
        if low in _OP_WORDS:
            tokens.append(_OP_WORDS[low])
        elif low in _NUM_WORDS:
            tokens.append(str(_NUM_WORDS[low]))
        else:
            tokens.append(low)
    expr = " ".join(tokens).strip().rstrip("?=! .")
    if not expr or not _EXPR_BODY_RE.match(expr):
        return None
    if not re.search(r"\d", expr) or not re.search(r"[+\-*/]", expr):
        return None
    return re.sub(r"\s+", " ", expr).strip()


_SITES = {
    "youtube": "https://www.youtube.com",
    "youtube music": "https://music.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "wikipedia": "https://www.wikipedia.org",
    "maps": "https://maps.google.com",
    "reddit": "https://www.reddit.com",
    "amazon": "https://www.amazon.com",
    "linkedin": "https://www.linkedin.com",
    "stackoverflow": "https://stackoverflow.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
    "deepseek": "https://chat.deepseek.com",
    "chatgpt": "https://chat.openai.com",
}
_SITE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|go to|browse to|visit|launch)\s+(?:the\s+|a\s+)?"
    r"(?P<site>[a-z0-9 .-]+?)(?:\s+(?:website|site|page))?\s*[.!]?\s*$",
    re.IGNORECASE,
)


def _fast_open_site(task: str) -> str | None:
    """Return a URL when the task is 'open <known site>' (e.g. 'open youtube')."""
    m = _SITE_RE.match(task or "")
    if not m:
        return None
    candidate = m.group("site").strip().lower()
    if candidate in _SITES:
        return _SITES[candidate]
    for name, url in _SITES.items():
        if name in candidate:
            return url
    tok = candidate.replace(" ", "")
    if "." in tok and " " not in candidate and tok.replace(".", "").isalnum():
        return "https://" + tok
    return None


_OPEN_TYPE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:open|launch|start)\s+(?:the\s+|a\s+)?(?P<app>calculator|galculator|calc)\b"
    r"[\s,]*(?:and|then)?[\s,]*(?:type|enter|put|input|write|calculate|compute)?\s*(?P<expr>.+?)\s*[.!]?\s*$",
    re.IGNORECASE,
)


def _fast_open_and_type(task: str):
    """'open calculator and type 2+2' -> ('calculator', '2+2')."""
    m = _OPEN_TYPE_RE.match(task or "")
    if not m:
        return None
    expr = _parse_arithmetic(m.group("expr"))
    if not expr:
        return None
    return ("calculator", expr)


def _fast_vague(task: str):
    """Detect vague 'search X ... play first video' / 'search X on google' intents."""
    t = (task or "").strip()
    low = t.lower()
    if "search" in low and ("play" in low or "youtube" in low or "video" in low):
        m = re.search(r"search\s+(?:for\s+)?(.+?)(?:\s+and\s+play|\s+play\b|\s+on\s+youtube|\.|$)", t, re.IGNORECASE)
        q = (m.group(1).strip() if m else "").strip()
        return ("youtube", q, "play" in low)
    if "search" in low and ("google" in low or "browser" in low or "web" in low):
        m = re.search(r"search\s+(?:for\s+)?(.+?)(?:\s+and\b|\.|$)", t, re.IGNORECASE)
        q = (m.group(1).strip() if m else "").strip()
        return ("google", q, False)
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

    def _run_fast_url(self, url: str) -> AgentState:
        """Fast-path: open a URL in the sandboxed Chromium (no LLM round-trips)."""
        from .tools import launch_url
        step = PlanStep(id="1", description=f"Open {url}", verify_criteria="page opened", tool_tier=ToolTier.browser)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Opening {url} in the browser", {"step_id": "1", "status": "ACTIVE"})
        result = launch_url(url)
        self.state.steps_used = 1
        if result.get("ok"):
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"Opened {url}", {"verdict": "PASS", "step_id": "1", "status": "PASS"})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        return self.state

    def _run_calc_followup(self, expr: str) -> AgentState:
        """Follow-up fast-path: type an arithmetic expression into the open calculator."""
        step = PlanStep(id="1", description=f"Type {expr} into the calculator", verify_criteria="calculator computes result", tool_tier=ToolTier.gui)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Typing {expr} into the open calculator", {"step_id": "1", "status": "ACTIVE"})
        ok = True
        try:
            focus = getattr(self.sandbox, "focus_window", None)
            focused = False
            if callable(focus):
                try:
                    res = focus("galculator")
                    focused = bool(res.get("ok")) if isinstance(res, dict) else True
                except Exception:
                    focused = False
            if not focused:
                from .tools import launch_app
                launch_app("calculator", wait=0.6)
            time.sleep(0.25)
            self.sandbox.gui_type(expr)
            time.sleep(0.2)
            self.sandbox.gui_hotkey("Return")
        except Exception as exc:
            ok = False
            self.emit("VERIFIER", "VERIFIER", f"follow-up failed: {exc}", {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
        self.state.steps_used = 1
        if ok:
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"Typed {expr} into the calculator and pressed Return", {"verdict": "PASS", "step_id": "1", "status": "PASS"})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        return self.state

    def _run_open_and_type(self, app_key: str, expr: str) -> AgentState:
        """Fast-path: open the calculator and type an expression into it."""
        from .tools import launch_app
        step = PlanStep(id="1", description=f"Open {app_key} and type {expr}", verify_criteria="typed into app", tool_tier=ToolTier.gui)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Opening {app_key} and typing {expr}", {"step_id": "1", "status": "ACTIVE"})
        ok = True
        try:
            focus = getattr(self.sandbox, "focus_window", None)
            focus_name = "galculator" if app_key == "calculator" else app_key
            focused = False
            if callable(focus):
                try:
                    res = focus(focus_name)
                    focused = bool(res.get("ok")) if isinstance(res, dict) else True
                except Exception:
                    focused = False
            if not focused:
                launch_app(app_key, wait=0.8)
                if callable(focus):
                    try:
                        focus(focus_name)
                    except Exception:
                        pass
            time.sleep(0.25)
            self.sandbox.gui_type(expr)
            time.sleep(0.2)
            self.sandbox.gui_hotkey("Return")
        except Exception as exc:
            ok = False
            self.emit("VERIFIER", "VERIFIER", f"open+type failed: {exc}", {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
        self.state.steps_used = 1
        if ok:
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"Typed {expr} into {app_key} and pressed Return", {"verdict": "PASS", "step_id": "1", "status": "PASS"})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        return self.state

    def _run_youtube(self, query: str, play: bool) -> AgentState:
        """Deterministic YouTube search (+ play first video) via the Playwright browser."""
        from urllib.parse import quote_plus
        url = "https://www.youtube.com/results?search_query=" + quote_plus(query or "trending")
        step = PlanStep(id="1", description=f"YouTube search: {query}", verify_criteria="youtube page", tool_tier=ToolTier.browser)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Searching YouTube for '{query}'" + (" and playing the first video" if play else ""), {"step_id": "1", "status": "ACTIVE"})
        ok = False
        detail = ""
        try:
            res = self.browser.goto(url)
            ok = bool(res.get("ok"))
            detail = str(res.get("summary", ""))
            if ok and play:
                for sel in ("a#video-title", "ytd-video-renderer a#thumbnail", "a#video-title-link"):
                    try:
                        r = self.browser.click(sel)
                        if r.get("ok"):
                            detail = "played the first video"
                            break
                    except Exception:
                        continue
        except Exception as exc:
            detail = str(exc)
            ok = False
        self.state.steps_used = 1
        if ok:
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"YouTube: {detail}", {"verdict": "PASS", "step_id": "1", "status": "PASS"})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS"})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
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
        site_url = _fast_open_site(task)
        if site_url is not None:
            return self._run_fast_url(site_url)
        open_type = _fast_open_and_type(task)
        if open_type is not None:
            return self._run_open_and_type(open_type[0], open_type[1])
        vague = _fast_vague(task)
        if vague is not None:
            engine, query, play = vague
            if engine == "youtube":
                return self._run_youtube(query, play)
            if engine == "google":
                from urllib.parse import quote_plus
                return self._run_fast_url("https://www.google.com/search?q=" + quote_plus(query or ""))
        expr = _parse_arithmetic(task)
        if expr and session.last_app == "calculator":
            return self._run_calc_followup(expr)
        self.emit("PLANNER", "PLANNER", "Planning task")
        try:
            check_stop()
            lessons = top_lessons(task)
            context = session.recent_context()
            if context:
                lessons = [f"Context from previous commands: {context}"] + lessons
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

            # Surface any Guardian reasoning-safety decision to the operator/UI.
            for r in execution["calls"]:
                res = r.get("result", {}) or {}
                if res.get("error_code") in ("SECURITY_BLOCKED", "NEEDS_CONFIRMATION"):
                    decision = "BLOCKED" if res.get("error_code") == "SECURITY_BLOCKED" else "CONFIRM"
                    self.emit("GUARDIAN", "SAFETY", res.get("summary", ""), {"tool": r.get("name", ""), "decision": decision})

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
