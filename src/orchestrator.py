import ast
import inspect
import operator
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
    r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:open|launch|start|run|play)\s+(?:the\s+|a\s+|my\s+)?"
    r"(?P<app>[a-z0-9 _.-]+?)"
    r"(?:\s+(?:app|application|program|game|from\s+(?:the\s+)?desktop|on\s+(?:the\s+)?desktop|please))*"
    r"\s*[.!]?\s*$",
    re.IGNORECASE,
)


_COMPOUND_WORDS = {"and", "then", "calculate", "type", "write", "create", "press", "click", "make", "save", "delete"}


def _fast_open_app(task: str) -> str | None:
    """Return a known app key when the task is a pure single 'open/play X' intent."""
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
    r"^(?:and|then|please|now|ok|okay|so|do|what(?:'s| is)|can you|could you|calculate|compute|eval|type|enter|"
    r"work\s*out|figure\s*out|solve|evaluate)\b[\s,:]*",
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
    # common symbols / letter forms ("17 × 23", "17 x 23", "20 ÷ 4")
    "×": "*", "x": "*", "✕": "*", "·": "*", "÷": "/", "−": "-", "–": "-",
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
    "baidu": "https://www.baidu.com",
    "bing": "https://www.bing.com",
    "duckduckgo": "https://duckduckgo.com",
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
    r"[\s,]*(?:and|then)?[\s,]*(?:type|enter|put|input|write|calculate|compute|do|work\s+out|solve|evaluate)?\s*(?P<expr>.+?)\s*[.!]?\s*$",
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


def _clean_query(q: str) -> str:
    """Strip filler words from a spoken search query: 'a video titled music' -> 'music'."""
    original = (q or "").strip().strip("\"'").strip()
    cleaned = re.sub(
        r"^(?:for\s+)?(?:(?:a|the|some)\s+)?(?:music\s+)?(?:video|song|track|movie|clip)s?\s*"
        r"(?:titled|named|called|about|of|with\s+the\s+title|on)?\s*",
        "",
        original,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"^(?:titled|named|called)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+(?:video|videos|song|songs|clip|clips)$", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip().strip("\"'").strip()
    return cleaned or original


def _fast_vague(task: str):
    """Detect vague 'search X ... play first video' / 'search X on google' intents."""
    t = (task or "").strip()
    low = t.lower()
    if "search" in low and ("play" in low or "youtube" in low or "video" in low):
        m = re.search(r"search\s+(?:for\s+)?(.+?)(?:\s+and\s+play|\s+play\b|\s+on\s+youtube|\.|$)", t, re.IGNORECASE)
        q = _clean_query(m.group(1) if m else "") or "trending"
        return ("youtube", q, "play" in low)
    if "search" in low:
        m = re.search(
            r"search\s+(?:for\s+)?(.+?)(?:\s+and\b|\s+(?:on|in|with|using)\s+"
            r"(?:google|baidu|bing|duckduckgo|ddg|the\s+web|the\s+browser|browser|chrome|web)\b|\.|$)",
            t,
            re.IGNORECASE,
        )
        q = _clean_query(m.group(1) if m else "")
        engine = "google"
        if "baidu" in low:
            engine = "baidu"
        elif "bing" in low:
            engine = "bing"
        elif "duckduckgo" in low or "ddg" in low:
            engine = "duckduckgo"
        return (engine, q, False)
    return None


_SCREENSHOT_RE = re.compile(
    r"(?:^|\b)(?:take|grab|capture|save|do|make|show)?\s*(?:a\s+|the\s+)?(?:screen\s?shot|screenshot|capture\s+(?:the\s+)?screen)\b",
    re.IGNORECASE,
)


def _fast_screenshot(task: str) -> str | None:
    """'take a screenshot' / 'screenshot of the screen as bob.png' -> filename."""
    t = (task or "").strip()
    if not t:
        return None
    low = t.lower()
    if not _SCREENSHOT_RE.search(low):
        return None
    # Never hijack compound tasks that start with another action.
    if re.match(r"^\s*(?:please\s+)?(?:open|launch|start|run|type|enter|search|play|click|go\s+to|browse|delete|create|write)\b", low):
        return None
    m = re.search(r"([A-Za-z0-9_.-]+\.png)\b", t)
    return m.group(1) if m else "screenshot.png"


_DESCRIBE_HINTS = (
    "what's on the screen", "what is on the screen", "what's on my screen", "what is on my screen",
    "what do you see", "what can you see", "describe the screen", "describe what you see",
    "analyze the screen", "analyse the screen", "read the screen", "look at the screen",
    "what's currently on", "what is currently on", "screen analysis", "what's showing",
    "what is showing", "take a look at the screen",
)


def _fast_describe(task: str) -> str | None:
    """Return the question when the task asks the agent to look at / describe the screen."""
    t = (task or "").strip()
    low = t.lower()
    if any(hint in low for hint in _DESCRIBE_HINTS):
        return t
    return None


_CALC_IN_RE = re.compile(
    r"^\s*(?:please\s+|now\s+)?(?:calculate|compute|evaluate|work\s+out|type|enter|input|put)\s+(?P<expr>.+?)\s+"
    r"(?:in|into|on|with|using)\s+(?:the\s+)?(?:calculator|galculator|calc)\s*[.!]?\s*$",
    re.IGNORECASE,
)
_CALC_USE_RE = re.compile(
    r"^\s*(?:please\s+)?use\s+(?:the\s+)?(?:calculator|galculator|calc)\s+(?:to\s+)?"
    r"(?:calculate|compute|evaluate|type|enter|input)\s+(?P<expr>.+?)\s*[.!]?\s*$",
    re.IGNORECASE,
)
_CALC_INVERSE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:type|enter|input|put)\s+(?P<expr>.+?)\s+into\s+(?:the\s+)?(?:calculator|galculator|calc)\s*[.!]?\s*$",
    re.IGNORECASE,
)


def _fast_calc_typing(task: str):
    """'calculate 12*12 in calculator' / 'use the calculator to type 5+5' -> ('calculator', expr)."""
    for rx in (_CALC_IN_RE, _CALC_USE_RE, _CALC_INVERSE_RE):
        m = rx.match(task or "")
        if m:
            expr = _parse_arithmetic(m.group("expr"))
            if expr:
                return ("calculator", expr)
    return None


_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _eval_arithmetic(expr: str) -> str | None:
    """Safely evaluate a simple arithmetic expression -> string result (or None)."""
    try:
        node = ast.parse(str(expr), mode="eval").body
    except SyntaxError:
        return None

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN_OPS:
            return _BIN_OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError("unsupported")

    try:
        value = ev(node)
    except Exception:
        return None
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(round(value, 6))
    return str(value)


_CALC_OP_TAIL_RE = re.compile(
    r"(?P<op>[+\-*/×÷]|\bplus\b|\badd\b|\bminus\b|\bsubtract\b|\btimes\b|\bmultiply(?:\s+by)?\b|"
    r"\bdivide(?:\s+by)?\b|\bover\b)\s*(?P<num>-?\d+(?:\.\d+)?)\s*[.!?]?\s*$",
    re.IGNORECASE,
)
_CALC_OP_MAP = {
    "plus": "+", "add": "+", "minus": "-", "subtract": "-", "times": "*",
    "multiply": "*", "multiply by": "*", "divide": "/", "divide by": "/",
    "over": "/", "×": "*", "÷": "/",
}


def _fast_calc_followup_phrase(task: str, current: str | None, in_calc: bool = False):
    """'do whatever you have in calculator -10' (current=42) -> '42-10'."""
    if not current:
        return None
    t = (task or "").strip()
    low = t.lower()
    if "calculator" not in low and not in_calc:
        return None
    m = _CALC_OP_TAIL_RE.search(t)
    if not m:
        return None
    head = t[:m.start()].strip()
    if any(ch.isdigit() for ch in head) or len(head.split()) > 8:
        return None
    op = " ".join(m.group("op").lower().split())
    sym = _CALC_OP_MAP.get(op, op)
    expr = f"{current}{sym}{m.group('num')}"
    return _parse_arithmetic(expr) or expr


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
            try:
                self.event_callback(event)
            except Exception:
                pass

    def run(self, task: str) -> AgentState:
        return self.run_task(task)

    def _execute_step(self, step, screenshot):
        """Call the executor, passing a screenshot when it supports vision."""
        try:
            params = inspect.signature(self.executor.execute).parameters
            if "screenshot" in params:
                return self.executor.execute(step, self.state, self.sandbox, self.browser, screenshot=screenshot)
        except Exception:
            pass
        return self.executor.execute(step, self.state, self.sandbox, self.browser)

    def _verify(self, criteria, sensor, task, screenshot):
        """Call the verifier, passing a screenshot when it supports vision."""
        try:
            params = inspect.signature(self.verifier.verify).parameters
            if "screenshot" in params:
                return self.verifier.verify(criteria, self.sandbox, self.browser, sensor, task, screenshot=screenshot)
        except Exception:
            pass
        return self.verifier.verify(criteria, self.sandbox, self.browser, sensor, task)

    def _run_fast_screenshot(self, filename: str) -> AgentState:
        """Fast-path: capture the desktop and save it to ~/Desktop/<filename>."""
        import shutil as _shutil
        safe_name = Path(filename).name or "screenshot.png"
        dest = Path.home() / "Desktop" / safe_name
        step = PlanStep(id="1", description=f"Take a screenshot and save it as {safe_name}",
                        verify_criteria="screenshot file exists on the Desktop", tool_tier=ToolTier.gui)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", f"Capturing the desktop → {safe_name}", {"step_id": "1", "status": "ACTIVE"})
        ok = False
        shot = ""
        detail = ""
        try:
            shot = self.sandbox.take_screenshot()
            if shot:
                dest.parent.mkdir(parents=True, exist_ok=True)
                _shutil.copy2(shot, dest)
                ok = dest.exists() and dest.stat().st_size > 0
                detail = f"saved to {dest}"
            else:
                detail = "screenshot backend returned no file"
        except Exception as exc:
            detail = str(exc)
        self.state.steps_used = 1
        if ok:
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", f"Screenshot {detail}", {"verdict": "PASS", "step_id": "1", "status": "PASS", "screenshot": str(dest)})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS", "screenshot": str(dest)})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("VERIFIER", "VERIFIER", f"Screenshot failed: {detail}", {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        return self.state

    def _run_describe_screen(self, question: str) -> AgentState:
        """Fast-path: capture the desktop and answer a question about it with vision."""
        from .llm import get_client_for_role
        step = PlanStep(id="1", description="Analyze what is currently on the screen",
                        verify_criteria="screen contents described", tool_tier=ToolTier.gui)
        self.state.plan = [step]
        self.emit("PLANNER", "PLAN", "Plan created", {"steps": [step.model_dump()]})
        step.status = StepStatus.active
        self.emit("EXECUTOR", "EXECUTOR", "Taking a screenshot to analyze the current screen", {"step_id": "1", "status": "ACTIVE"})
        answer = ""
        ok = False
        try:
            shot = self.sandbox.take_screenshot()
            llm = get_client_for_role("verifier")
            content = [{
                "type": "text",
                "text": (
                    "This is a screenshot of an Ubuntu desktop. Answer the user's question about what is on the screen. "
                    "Be specific: list visible windows/apps, the focused window, and any notable on-screen text or values.\n"
                    f"Question: {question}"
                ),
            }]
            if hasattr(llm, "image_part"):
                content.append(llm.image_part(shot))
            response = llm.chat([
                {"role": "system", "content": "You are the vision analyst of a computer-use agent. Describe only what is visibly on screen; do not guess."},
                {"role": "user", "content": content},
            ])
            answer = (response.choices[0].message.content or "").strip()
            ok = bool(answer)
        except Exception as exc:
            answer = f"screen analysis failed: {exc}"
        self.state.steps_used = 1
        if ok:
            step.status = StepStatus.pass_
            self.state.current_step = 1
            self.emit("VERIFIER", "VERIFIER", answer[:1500], {"verdict": "PASS", "step_id": "1", "status": "PASS", "answer": answer[:1500]})
            self.state.status = AgentStatus.success
            self.emit("SYSTEM", "STATUS", "Task SUCCESS", {"status": "SUCCESS", "answer": answer[:1500]})
        else:
            step.status = StepStatus.fail
            self.state.status = AgentStatus.failure
            self.emit("VERIFIER", "VERIFIER", answer[:1500], {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
            self.emit("SYSTEM", "STATUS", "Task FAILURE", {"status": "FAILURE"})
        return self.state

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

    def _remember_calc(self, expr: str) -> None:
        """Remember the calculator's new value so follow-ups like 'minus 10' work."""
        try:
            value = _eval_arithmetic(expr)
            if value is not None:
                session.set_last_calc(value)
            session.set_last_app("calculator")
        except Exception:
            pass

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
            self._remember_calc(expr)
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
            self._remember_calc(expr)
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
            youtube_fn = getattr(self.browser, "youtube", None)
            res = None
            if callable(youtube_fn):
                try:
                    res = youtube_fn(query, play)
                except Exception as exc:
                    res = {"ok": False, "summary": f"browser automation failed: {exc}", "output": ""}
            else:
                res = self.browser.goto(url)
                if res.get("ok") and play:
                    for sel in ("a#video-title", "ytd-video-renderer a#thumbnail", "a#video-title-link"):
                        try:
                            r = self.browser.click(sel)
                            if r.get("ok"):
                                res = {"ok": True, "summary": "played the first video", "output": ""}
                                break
                        except Exception:
                            continue
            if not res.get("ok"):
                # Fallback: open the results page in the visible Chromium app so the
                # user still sees results even when Playwright automation fails.
                try:
                    from .tools import launch_url
                    fb = launch_url(url)
                    if fb.get("ok"):
                        res = {"ok": True, "summary": f"YouTube results for '{query}' (visible browser fallback)", "output": url}
                except Exception:
                    pass
            ok = bool(res.get("ok"))
            detail = str(res.get("summary") or res.get("output") or "")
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
            self.emit("VERIFIER", "VERIFIER", f"YouTube failed: {detail}", {"verdict": "FAIL", "step_id": "1", "status": "FAIL"})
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
            if fast_app == "pong" and re.search(r"\bplay\b", task or "", re.IGNORECASE):
                return self._run_fast_open("pong autoplay")
            return self._run_fast_open(fast_app)
        site_url = _fast_open_site(task)
        if site_url is not None:
            return self._run_fast_url(site_url)
        open_type = _fast_open_and_type(task)
        if open_type is not None:
            return self._run_open_and_type(open_type[0], open_type[1])
        calc_type = _fast_calc_typing(task)
        if calc_type is not None:
            return self._run_open_and_type(calc_type[0], calc_type[1])
        calc_phrase = _fast_calc_followup_phrase(task, session.last_calc, session.last_app == "calculator")
        if calc_phrase is not None:
            return self._run_calc_followup(calc_phrase)
        vague = _fast_vague(task)
        if vague is not None:
            engine, query, play = vague
            if engine == "youtube":
                return self._run_youtube(query, play)
            engines = {
                "google": "https://www.google.com/search?q=",
                "baidu": "https://www.baidu.com/s?wd=",
                "bing": "https://www.bing.com/search?q=",
                "duckduckgo": "https://duckduckgo.com/?q=",
            }
            if engine in engines:
                from urllib.parse import quote_plus
                return self._run_fast_url(engines[engine] + quote_plus(query or ""))
        screenshot_name = _fast_screenshot(task)
        if screenshot_name is not None:
            return self._run_fast_screenshot(screenshot_name)
        describe_question = _fast_describe(task)
        if describe_question is not None:
            return self._run_describe_screen(describe_question)
        expr = _parse_arithmetic(task)
        if expr:
            if session.last_app == "calculator":
                return self._run_calc_followup(expr)
            return self._run_open_and_type("calculator", expr)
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
            before_files.update(snapshot_workspace(Path.home() / "Documents"))
            need_screen = str(getattr(step.tool_tier, "value", step.tool_tier)) != "shell"
            before_screen = None
            if need_screen:
                try:
                    before_screen = self.sandbox.take_screenshot()
                except Exception:
                    pass

            try:
                check_stop()
                execution = self._execute_step(step, before_screen)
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

            # Surface actual tool outputs (e.g. the Python analysis stdout) in the chat/log.
            for r in execution["calls"]:
                res = r.get("result", {}) or {}
                tool_name = str(r.get("name", ""))
                if tool_name in ("step_done", "ask_user_confirm"):
                    continue
                output = str(res.get("output") or "").strip()
                summary = str(res.get("summary") or "")
                msg = f"{tool_name}: {summary}" if summary else tool_name
                if output:
                    msg += "\n" + output[:1500]
                self.emit("EXECUTOR", "TOOL", msg, {"tool": tool_name, "ok": bool(res.get("ok"))})

            after_files = snapshot_workspace(Path.home() / "Desktop")
            after_files.update(snapshot_workspace(Path.home() / "Downloads"))
            after_files.update(snapshot_workspace(Path.home() / "Documents"))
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
                verdict = self._verify(step.verify_criteria, sensor, task, after_screen)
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

        final_shot = None
        try:
            final_shot = self.sandbox.take_screenshot()
        except Exception:
            pass
        final = self._verify(
            f"The original user task is fully completed: {task}",
            compute_sensor_report({}, {}, None, None),
            task,
            final_shot,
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
