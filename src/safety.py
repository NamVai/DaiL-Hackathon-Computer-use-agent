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
)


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
