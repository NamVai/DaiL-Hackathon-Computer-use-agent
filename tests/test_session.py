"""Session memory + follow-up (e.g. '50000+95000' after 'open calculator') tests."""

from src.orchestrator import Orchestrator, _parse_arithmetic
from src.session import SessionMemory, session


def test_parse_arithmetic():
    assert _parse_arithmetic("50000+95000") == "50000+95000"
    assert _parse_arithmetic("what is 12 * 3") == "12 * 3"
    assert _parse_arithmetic("calculate 10+16") == "10+16"
    assert _parse_arithmetic("Open calculator") is None
    assert _parse_arithmetic("create a file at ~/Desktop/x.txt") is None


def test_parse_arithmetic_words_and_compound():
    assert _parse_arithmetic("and calculate five + 10") == "5 + 10"
    assert _parse_arithmetic("five plus ten") == "5 + 10"
    assert _parse_arithmetic("what is 12 times 3") == "12 * 3"
    assert _parse_arithmetic("20 divided by 4") == "20 / 4"


def test_session_memory_tracks_app_and_history(tmp_path, monkeypatch):
    import src.session as sessmod
    monkeypatch.setattr(sessmod, "SESSION_PATH", tmp_path / "session.json")
    m = SessionMemory()
    m.set_last_app("calculator")
    m.record("Open calculator", "SUCCESS", 1, 0.7)
    assert m.last_app == "calculator"
    assert m.app_confidence("calculator") > 0.5
    ctx = m.recent_context()
    assert "calculator" in ctx
    assert "Open calculator" in ctx


class _FakeSandbox:
    def __init__(self):
        self.typed = []
        self.keys = []

    def take_screenshot(self):
        return None

    def focus_window(self, name):
        return {"ok": True}

    def gui_type(self, text):
        self.typed.append(text)
        return {"ok": True}

    def gui_hotkey(self, keys):
        self.keys.append(keys)
        return {"ok": True}


class _BoomPlanner:
    def plan(self, *args, **kwargs):
        raise AssertionError("planner must not be called for the follow-up fast path")


def test_calc_followup_types_expression_without_llm():
    old = session.last_app
    session.last_app = "calculator"
    try:
        sb = _FakeSandbox()
        state = Orchestrator(
            sandbox=sb, browser=object(), planner=_BoomPlanner(),
            executor=object(), verifier=object(), replanner=object(),
        ).run("50000+95000")
        assert state.status.value == "SUCCESS"
        assert sb.typed == ["50000+95000"]
        assert sb.keys == ["Return"]
    finally:
        session.last_app = old
