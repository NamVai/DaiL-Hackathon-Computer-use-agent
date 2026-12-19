"""Fast-path tests: screenshot, screen analysis, calculator phrasings."""

from PIL import Image

from src.orchestrator import (
    Orchestrator,
    _fast_calc_typing,
    _fast_describe,
    _fast_open_and_type,
    _fast_screenshot,
)


def test_fast_screenshot_detection():
    assert _fast_screenshot("take a screenshot") == "screenshot.png"
    assert _fast_screenshot("Take a screenshot and save it as bob.png") == "bob.png"
    assert _fast_screenshot("capture the screen") == "screenshot.png"
    assert _fast_screenshot("screenshot") == "screenshot.png"
    assert _fast_screenshot("open youtube") is None
    assert _fast_screenshot("open calculator and type 2+2") is None


def test_fast_describe_detection():
    assert _fast_describe("what's on the screen?") is not None
    assert _fast_describe("describe the screen") is not None
    assert _fast_describe("what do you see") is not None
    assert _fast_describe("open calculator") is None


def test_fast_calc_typing_phrasings():
    assert _fast_calc_typing("calculate 12*12 in the calculator") == ("calculator", "12*12")
    assert _fast_calc_typing("use the calculator to type 5+5") == ("calculator", "5+5")
    assert _fast_calc_typing("type 9*9 into the calculator") == ("calculator", "9*9")
    assert _fast_calc_typing("open calculator") is None
    assert _fast_open_and_type("open calculator and type 2+2") == ("calculator", "2+2")


def test_fast_vague_query_cleanup():
    from src.orchestrator import _fast_vague
    assert _fast_vague("open youtube and search for a video titled music") == ("youtube", "music", False)
    assert _fast_vague("open browser and search persona 5 royal and play the first video") == ("youtube", "persona 5 royal", True)
    assert _fast_vague("search for music videos")[1] == "music videos"
    assert _fast_vague("search cats on google") == ("google", "cats", False)


class _ShotSandbox:
    def __init__(self, shot):
        self.shot = shot

    def take_screenshot(self):
        return self.shot


def test_fast_screenshot_runner_saves_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    shot = tmp_path / "raw.png"
    Image.new("RGB", (8, 8), "red").save(shot)
    sb = _ShotSandbox(str(shot))
    state = Orchestrator(
        sandbox=sb, browser=object(), planner=object(),
        executor=object(), verifier=object(), replanner=object(),
    ).run("take a screenshot as bob.png")
    assert state.status.value == "SUCCESS"
    assert (tmp_path / "Desktop" / "bob.png").exists()


def test_emit_survives_raising_event_callback(tmp_path, monkeypatch):
    """A failing WS callback (e.g. asyncio.run after Playwright started) must not kill the run."""
    monkeypatch.setenv("HOME", str(tmp_path))
    shot = tmp_path / "raw.png"
    Image.new("RGB", (8, 8), "red").save(shot)

    def boom(event):
        raise RuntimeError("asyncio.run() cannot be called from a running event loop")

    state = Orchestrator(
        sandbox=_ShotSandbox(str(shot)), browser=object(), planner=object(),
        executor=object(), verifier=object(), replanner=object(),
        event_callback=boom,
    ).run("take a screenshot as bob.png")
    assert state.status.value == "SUCCESS"
    assert state.events, "events must still be recorded locally"
