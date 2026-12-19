"""Fast-path 'open <app>' detection + app launcher tests."""

from src.orchestrator import _fast_open_app, _fast_open_site
from src.tools import APP_COMMANDS, launch_app


def test_fast_open_detection():
    assert _fast_open_app("Open calculator") == "calculator"
    assert _fast_open_app("launch the browser") == "browser"
    assert _fast_open_app("open music player") == "music"
    assert _fast_open_app("start calendar") == "calendar"
    assert _fast_open_app("open phantom agent") == "phantom"


def test_fast_open_play_pong_phrasings():
    assert _fast_open_app("play pong") == "pong"
    assert _fast_open_app("play the pong game") == "pong"
    assert _fast_open_app("play pong game from desktop please") == "pong"
    assert _fast_open_app("open pong game on desktop") == "pong"
    assert "pong autoplay" in APP_COMMANDS
    assert "autoplay=1" in APP_COMMANDS["pong autoplay"][-1]


def test_fast_open_skips_compound_tasks():
    assert _fast_open_app("Create a file") is None
    assert _fast_open_app("Open calculator and calculate 10+16") is None
    assert _fast_open_app("open calculator then type 5") is None


def test_launch_app_unknown():
    from src.safety import STOP
    STOP.clear()
    r = launch_app("definitely-not-an-app")
    assert r["ok"] is False
    assert r["error_code"] == "UNKNOWN_APP"


def test_app_commands_cover_core_apps():
    for name in ("calculator", "browser", "libreoffice", "music", "calendar", "pong", "phantom"):
        assert name in APP_COMMANDS


def test_fast_open_site():
    assert _fast_open_site("open youtube") == "https://www.youtube.com"
    assert _fast_open_site("go to github") == "https://github.com"
    assert _fast_open_site("open example.com") == "https://example.com"
    assert _fast_open_site("open calculator") is None
