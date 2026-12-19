import hashlib
from pathlib import Path
from PIL import Image, ImageChops

from .state import SensorReport


def snapshot_workspace(root: str | Path) -> dict[str, tuple[int, int, str]]:
    root = Path(root)
    result = {}
    if not root.exists():
        return result
    for count, path in enumerate(root.rglob("*")):
        if count >= 500:
            break
        if path.is_file():
            stat = path.stat()
            result[str(path)] = (stat.st_size, int(stat.st_mtime_ns), f"{stat.st_mtime_ns}:{stat.st_size}")
    return result


def workspace_diff(before: dict, after: dict) -> tuple[bool, list[dict]]:
    changes = []
    for path in sorted(set(before) | set(after)):
        old = before.get(path)
        new = after.get(path)
        if old != new:
            changes.append({"path": path, "before": old, "after": new})
    return bool(changes), changes


def screenshot_diff(before: str | None, after: str | None) -> tuple[bool, float]:
    if not before or not after or not Path(before).exists() or not Path(after).exists():
        return False, 1.0
    with Image.open(before).convert("RGB").resize((160, 100)) as left:
        with Image.open(after).convert("RGB").resize((160, 100)) as right:
            diff = ImageChops.difference(left, right)
            hist = diff.convert("L").histogram()
            changed = sum(hist[2:])
            return changed > 0, changed / (160 * 100 * 255)


def compute_sensor_report(
    before_files: dict,
    after_files: dict,
    before_screen: str | None,
    after_screen: str | None,
    exit_code: int | None = None,
    stderr: str = "",
) -> SensorReport:
    file_changed, changes = workspace_diff(before_files, after_files)
    screen_changed, ratio = screenshot_diff(before_screen, after_screen)
    lower = stderr.lower()
    error_pattern = any(token in lower for token in ("error", "traceback", "exception", "not found", "permission denied"))
    flags = []
    if exit_code not in (None, 0):
        flags.append("EXIT_NONZERO")
    if error_pattern:
        flags.append("ERROR_PATTERN")
    if not screen_changed:
        flags.append("NO_SCREEN_CHANGE")
    if not file_changed:
        flags.append("NO_FILE_CHANGE")
    if "timed out" in lower:
        flags.append("TIMEOUT")
    return SensorReport(
        exit_code=exit_code,
        error_pattern=error_pattern,
        stderr=stderr[:4000],
        file_changed=file_changed,
        file_changes=changes,
        screenshot_changed=screen_changed,
        screenshot_diff_ratio=ratio,
        flags=flags,
    )
