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


def test_parse_arithmetic_symbols_and_work_out():
    assert _parse_arithmetic("work out 17 × 23") == "17 * 23"
    assert _parse_arithmetic("17 x 23") == "17 * 23"
    assert _parse_arithmetic("20 ÷ 4") == "20 / 4"


def test_fast_open_and_type_work_out():
    from src.orchestrator import _fast_open_and_type
    assert _fast_open_and_type("Open the calculator and work out 17 × 23.") == ("calculator", "17 * 23")
    assert _fast_open_and_type("open calculator do 10+10+10+4/5-5/5") == ("calculator", "10+10+10+4/5-5/5")


def test_fast_open_baidu_and_search_engines():
    from src.orchestrator import _fast_open_site, _fast_vague
    assert _fast_open_site("open baidu") == "https://www.baidu.com"
    assert _fast_vague("open baidu and search persona") == ("baidu", "persona", False)
    assert _fast_vague("search persona on baidu") == ("baidu", "persona", False)
    assert _fast_vague("search persona on bing") == ("bing", "persona", False)
    assert _fast_vague("search persona") == ("google", "persona", False)


def test_eval_arithmetic_and_calc_followup_phrase():
    from src.orchestrator import _eval_arithmetic, _fast_calc_followup_phrase
    assert _eval_arithmetic("17+25") == "42"
    assert _eval_arithmetic("42-10") == "32"
    assert _eval_arithmetic("7/2") == "3.5"
    assert _eval_arithmetic("2*3+4") == "10"
    assert _eval_arithmetic("import os") is None
    assert _fast_calc_followup_phrase("do whatever you have in calculator -10", "42") == "42-10"
    assert _fast_calc_followup_phrase("minus 10", "42", True) == "42-10"
    assert _fast_calc_followup_phrase("subtract 10", "42", True) == "42-10"
    assert _fast_calc_followup_phrase("add 5", "42", True) == "42+5"
    assert _fast_calc_followup_phrase("do whatever you have in calculator -10", None) is None


def test_fast_open_and_type():
    from src.orchestrator import _fast_open_and_type
    assert _fast_open_and_type("open calculator and type 2+2") == ("calculator", "2+2")
    assert _fast_open_and_type("open calculator and calculate five + 10") == ("calculator", "5 + 10")
    assert _fast_open_and_type("open calculator") is None
    assert _fast_open_and_type("open browser and search x") is None


def test_fast_vague():
    from src.orchestrator import _fast_vague
    r = _fast_vague("open browser and search persona 5 royal and play the first video")
    assert r is not None
    assert r[0] == "youtube"
    assert r[1] == "persona 5 royal"
    assert r[2] is True
    g = _fast_vague("search cats on google")
    assert g is not None and g[0] == "google"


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
