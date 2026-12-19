import os
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

from .base import Sandbox
from ..config import get_settings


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

    def _shot_path(self, tag: str) -> str:
        return Path(tempfile.gettempdir()) / f"agent-{tag}-{next(tempfile._get_candidate_names())}.png"

    def crosshair_frame(self, x: int, y: int) -> str:
        """Full desktop frame with a red crosshair drawn at (x, y)."""
        full = self.take_screenshot()
        out = self._shot_path("crosshair")
        with Image.open(full).convert("RGB") as img:
            draw = ImageDraw.Draw(img)
            draw.line([(x - 24, y), (x + 24, y)], fill=(217, 35, 35), width=3)
            draw.line([(x, y - 24), (x, y + 24)], fill=(217, 35, 35), width=3)
            draw.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(217, 35, 35), width=2)
            img.save(out)
        return str(out)

    def crop_around(self, x: int, y: int, size: int = 320, tag: str = "clickcrop") -> str:
        """Zoomed crop centred on (x, y), clamped to screen bounds."""
        full = self.take_screenshot()
        out = self._shot_path(tag)
        with Image.open(full).convert("RGB") as img:
            left = max(0, int(x) - size // 2)
            top = max(0, int(y) - size // 2)
            box = (left, top, left + size, top + size)
            img.crop(box).save(out)
        return str(out)

    def click_with_crops(self, x: int, y: int, settle_seconds: float | None = None) -> dict:
        """Verified GUI click: crosshair before, click, settle wait, zoomed crop after."""
        settle = settle_seconds if settle_seconds is not None else get_settings().click_settle_seconds
        before = self.crosshair_frame(x, y)
        click = self.gui_click(x, y)
        time.sleep(settle)
        after = self.crop_around(x, y, 320)
        return {
            "ok": click.get("ok", False),
            "error_code": click.get("error_code"),
            "summary": "verified click",
            "output": click.get("output", ""),
            "before": before,
            "after": after,
        }

    def gui_click(self, x: int, y: int) -> dict:
        completed = subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "clicked GUI coordinates", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def focus_window(self, name: str) -> dict:
        # Case-insensitive: find a matching window in `wmctrl -l`, activate by id.
        listing = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True)
        needle = (name or "").lower()
        target_id = None
        for line in listing.stdout.splitlines():
            parts = line.split(None, 3)
            if len(parts) >= 4 and needle and needle in parts[3].lower():
                target_id = parts[0]
                break
        if target_id:
            completed = subprocess.run(["wmctrl", "-i", "-a", target_id], capture_output=True, text=True)
            return tool_result(completed.returncode == 0, f"focused {name}", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")
        return tool_result(False, f"window not found: {name}", "", "NOT_FOUND")

    def gui_type(self, text: str) -> dict:
        # Per-key delay so GTK apps don't coalesce/drop repeated keys (e.g. "2+2", "00000").
        completed = subprocess.run(["xdotool", "type", "--delay", "150", "--", text], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "typed text", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def gui_hotkey(self, keys: str) -> dict:
        completed = subprocess.run(["xdotool", "key", keys], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, f"sent hotkey {keys}", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")

    def gui_scroll(self, direction: str, amount: int) -> dict:
        button = "5" if direction.lower() == "down" else "4"
        completed = subprocess.run(["xdotool", "click", "--repeat", str(amount), button], capture_output=True, text=True)
        return tool_result(completed.returncode == 0, "scrolled GUI", completed.stderr, None if completed.returncode == 0 else "EXIT_NONZERO")
