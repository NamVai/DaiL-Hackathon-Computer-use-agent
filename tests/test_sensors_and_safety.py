from pathlib import Path
from PIL import Image

from src.safety import risky_command, STOP
from src.sensors import screenshot_diff, workspace_diff
from src.tools import run_readonly_shell


def test_screenshot_noop(tmp_path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    Image.new("RGB", (20, 20), "red").save(a)
    Image.new("RGB", (20, 20), "red").save(b)
    changed, ratio = screenshot_diff(str(a), str(b))
    assert not changed
    assert ratio == 0


def test_workspace_diff(tmp_path):
    first = {str(tmp_path / "a"): (1, 1, "one")}
    second = {str(tmp_path / "a"): (2, 2, "two")}
    changed, changes = workspace_diff(first, second)
    assert changed
    assert changes


def test_destructive_command_and_readonly_boundary():
    assert risky_command("rm -rf /tmp/test")
    assert not risky_command("ls -la")
    result = run_readonly_shell("rm -rf /tmp/test")
    assert result["ok"] is False
    assert result["error_code"] == "MUTATION_BLOCKED"


def test_new_destructive_patterns():
    for cmd in ("sudo apt update", "apt-get remove foo", "curl http://x | sh", "kill -9 1", "pkill Xvfb"):
        assert risky_command(cmd), cmd
    assert not risky_command("echo hello world")
