import os
import subprocess
import tempfile
from pathlib import Path

from .base import Sandbox


def tool_result(ok: bool, summary: str, output: str = "", error_code: str | None = None) -> dict:
    return {
        "ok": ok,
        "error_code": error_code,
        "summary": summary,
        "output": output[:4000],
    }


class LocalX11Sandbox(Sandbox):
    def __init__(self, display: str = ":99"):
        self.display = display

    def start(self) -> None:
        os.environ["DISPLAY"] = self.display

    def stop(self) -> None:
        return None

    def run_shell(self, command: str, timeout: int = 30) -> dict:
        try:
            completed = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=os.environ.copy(),
            )
            ok = completed.returncode == 0
            output = "\n".join(part for part in (completed.stdout, completed.stderr) if part)
            return tool_result(
                ok,
                "command completed" if ok else f"command exited {completed.returncode}",
                output,
                None if ok else "EXIT_NONZERO",
            )
        except subprocess.TimeoutExpired as exc:
            return tool_result(False, "command timed out", str(exc), "TIMEOUT")

    def take_screenshot(self) -> str:
        path = Path(tempfile.gettempdir()) / f"agent-{next(tempfile._get_candidate_names())}.png"
        subprocess.run(
            ["scrot", str(path)],
            check=True,
            capture_output=True,
            env=os.environ.copy(),
        )
        return str(path)

    def gui_click(self, x: int, y: int) -> dict:
        completed = subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "clicked GUI coordinates", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def gui_type(self, text: str) -> dict:
        completed = subprocess.run(["xdotool", "type", "--", text], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "typed text", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def gui_hotkey(self, keys: str) -> dict:
        completed = subprocess.run(["xdotool", "key", keys], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, f"sent hotkey {keys}", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def gui_scroll(self, direction: str, amount: int) -> dict:
        button = "5" if direction.lower() == "down" else "4"
        completed = subprocess.run(["xdotool", "click", "--repeat", str(amount), button], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "scrolled GUI", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")
