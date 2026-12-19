import ast
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader

from .safety import check_stop, risky_command


EXECUTOR_TOOLS = [
    {"type": "function", "function": {"name": "run_shell", "description": "Run a shell command", "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "timeout": {"type": "integer"}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "run_python_batch", "description": "Run deterministic Python for file/PDF/CSV tasks (restricted)", "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {"name": "take_screenshot", "description": "Capture the desktop", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "gui_click", "description": "Click desktop coordinates (verified, returns before/after crops)", "parameters": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["x", "y"]}}},
    {"type": "function", "function": {"name": "gui_type", "description": "Type text into focused GUI", "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}},
    {"type": "function", "function": {"name": "gui_hotkey", "description": "Send hotkey", "parameters": {"type": "object", "properties": {"keys": {"type": "string"}}, "required": ["keys"]}}},
    {"type": "function", "function": {"name": "gui_scroll", "description": "Scroll GUI", "parameters": {"type": "object", "properties": {"direction": {"type": "string"}, "amount": {"type": "integer"}}, "required": ["direction"]}}},
    {"type": "function", "function": {"name": "browser_action", "description": "Browser action: goto, click, type, read, snapshot, click_ref", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "target": {"type": "string"}, "text": {"type": "string"}, "ref": {"type": "string"}, "snapshot_id": {"type": "integer"}}, "required": ["action"]}}},
    {"type": "function", "function": {"name": "ask_user_confirm", "description": "Ask for confirmation", "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}},
    {"type": "function", "function": {"name": "step_done", "description": "Mark executor step complete", "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}}},
]


VERIFIER_TOOLS = [
    {"type": "function", "function": {"name": "take_screenshot", "description": "Capture desktop read-only", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "inspect_file", "description": "Inspect a file or directory", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "browser_read", "description": "Read current browser page", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "run_readonly_shell", "description": "Run a read-only shell command", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "submit_verdict", "description": "Submit strict verification verdict", "parameters": {"type": "object", "properties": {"verdict": {"type": "string", "enum": ["PASS", "FAIL", "NEEDS_USER"]}, "evidence": {"type": "string"}}, "required": ["verdict", "evidence"]}}},
]


FORBIDDEN_MODULES = {
    "os", "subprocess", "socket", "sys", "shutil", "importlib", "ctypes",
    "builtins", "multiprocessing", "signal", "pickle", "marshal", "atexit",
}
FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint",
}
FORBIDDEN_ATTRS = {"system", "popen", "spawn", "run", "call", "check_output", "check_call", "Popen", "exec", "eval"}


def _call_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def validate_python(code: str) -> str | None:
    """AST safety validator. Returns an error string if unsafe, else None."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"SyntaxError: {exc}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in FORBIDDEN_MODULES:
                    return f"forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in FORBIDDEN_MODULES:
                return f"forbidden import: {node.module}"
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in FORBIDDEN_CALLS:
                return f"forbidden call: {name}"
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTRS:
                return f"forbidden attribute: {node.attr}"
    return None


def truncate_output(text: str) -> str:
    return text[:4000]


def result(ok: bool, summary: str, output: str = "", error_code: str | None = None) -> dict:
    return {"ok": ok, "error_code": error_code, "summary": summary, "output": truncate_output(output)}


def run_python_batch(code: str, timeout: int = 30) -> dict:
    """PTC batch tool: deterministic file/PDF/CSV tasks, AST-guarded + cwd-restricted."""
    check_stop()
    err = validate_python(code)
    if err:
        return result(False, "code blocked by AST guard", err, "BLOCKED")
    agent_home = Path("/home/agent")
    cwd = str(agent_home) if agent_home.exists() else "."
    try:
        completed = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            env={**os.environ, "HOME": cwd},
        )
    except subprocess.TimeoutExpired as exc:
        return result(False, "python batch timed out", str(exc), "TIMEOUT")
    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
    return result(completed.returncode == 0, "python batch completed", output, None if completed.returncode == 0 else "EXIT_NONZERO")


def inspect_file(path: str) -> dict:
    p = Path(path).expanduser()
    if not p.exists():
        return result(False, "path not found", "", "NOT_FOUND")
    if p.is_dir():
        names = [str(x) for x in sorted(p.iterdir())[:200]]
        return result(True, "directory listing", "\n".join(names))
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(p))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        return result(True, "PDF text", text)
    if suffix in (".png", ".jpg", ".jpeg", ".gif"):
        return result(True, "binary image", str(p))
    if suffix in (".txt", ".csv", ".json", ".log", ".md", ".py"):
        return result(True, "text file", p.read_text(encoding="utf-8", errors="replace"))
    return result(False, "unsupported file type", "", "UNSUPPORTED")


READONLY_COMMANDS = ("ls", "cat", "head", "tail", "find", "grep", "pwd", "wc", "file", "stat", "sed", "which", "du", "ps")


def run_readonly_shell(command: str) -> dict:
    check_stop()
    if risky_command(command) or ">" in command or "|" in command or "&" in command:
        return result(False, "mutation or shell operator blocked", "", "MUTATION_BLOCKED")
    try:
        parts = shlex.split(command)
    except ValueError as exc:
        return result(False, "invalid command", str(exc), "INVALID")
    if not parts or parts[0].split("/")[-1] not in READONLY_COMMANDS:
        return result(False, "command is not read-only", "", "MUTATION_BLOCKED")
    completed = subprocess.run(parts, capture_output=True, text=True, timeout=30)
    return result(completed.returncode == 0, "read-only command completed", completed.stdout + completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")
