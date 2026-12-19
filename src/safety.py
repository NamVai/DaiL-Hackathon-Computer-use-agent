import re
import threading

STOP = threading.Event()
CONFIRM = threading.Event()
CONFIRM_RESULT = False

DESTRUCTIVE_PATTERNS = (
    r"\brm\s+-rf\b",
    r"\brm\b",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bdd\b",
    r"\bmkfs\b",
    r"\bfdisk\b",
    r"\bformat\b",
    r"\bgit\s+reset\s+--hard\b",
    r">\s*/",
    r"\bsudo\b",
    r"\bapt(-get)?\s+(remove|purge|autoremove)\b",
    r"\b(curl|wget)\b.*\|\s*(sh|bash)\b",
    r"\bpkill\s+(-f\s+)?(xvfb|uvicorn|fluxbox|x11vnc|websockify|pcmanfm)",
    r"\bkill\s+(-9\s+)?1\b",
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:",
    r"\bchmod\s+-R\s+777\s+/\b",
    r"\brm\s+-rf\s+/\b",
)

# Action-reversibility tiers (canonical classification).
REVERSIBLE_ACTIONS = {
    "take_screenshot", "browser_read", "run_readonly_shell", "inspect_file",
    "step_done", "submit_verdict",
}
COMPENSATABLE_ACTIONS = {
    "run_shell", "run_python_batch", "browser_action", "gui_type",
    "gui_click", "gui_hotkey", "gui_scroll",
}
IRREVERSIBLE_ACTIONS: set[str] = set()


def classify_action(action_name: str) -> str:
    """Map an action name to REVERSIBLE | COMPENSATABLE | IRREVERSIBLE."""
    if action_name in REVERSIBLE_ACTIONS:
        return "REVERSIBLE"
    if action_name in IRREVERSIBLE_ACTIONS:
        return "IRREVERSIBLE"
    return "COMPENSATABLE"


def risky_command(command: str) -> bool:
    lower = command.lower()
    return any(re.search(pattern, lower) for pattern in DESTRUCTIVE_PATTERNS)


def check_stop() -> None:
    if STOP.is_set():
        raise RuntimeError("STOP")


def request_confirmation(reason: str, timeout: float = 300) -> bool:
    global CONFIRM_RESULT
    CONFIRM.clear()
    CONFIRM_RESULT = False
    if STOP.wait(timeout=0):
        return False
    CONFIRM.wait(timeout)
    if STOP.is_set():
        return False
    return CONFIRM_RESULT
