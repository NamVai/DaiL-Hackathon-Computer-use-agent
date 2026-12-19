"""Phase E tests: SOTA upgrades, proxy routes, rollback, and API parity."""

from fastapi.testclient import TestClient

from src.bbon import BestOfN
from src.llm import RoleLLM, _is_ollama_url
from src.rollback import rollback
from src.safety import classify_action
from src.server import app
from src.skills import ensure_seed_skills, list_skills, skill_index
from src.telemetry import Tracer, read_trace
from src.tools import run_python_batch, validate_python


def test_effort_cascade_and_max_tokens_omission():
    llm = RoleLLM("planner")
    payload = llm.build_payload([{"role": "user", "content": "hi"}])
    assert "reasoning_effort" in payload
    assert payload["reasoning_effort"] == "high"
    assert "max_tokens" not in payload


def test_reasoning_content_followup_injection():
    llm = RoleLLM("executor")
    msgs = [
        {"role": "user", "content": "do it"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}]},
    ]
    payload = llm.build_payload(msgs, follow_up=True, reasoning_content="thinking...")
    assistant = [m for m in payload["messages"] if m.get("role") == "assistant"][0]
    assert assistant.get("reasoning_content") == "thinking..."


def test_ollama_url_detection():
    assert _is_ollama_url("http://localhost:11434/v1")
    assert _is_ollama_url("http://host.docker.internal:11434/v1")
    assert not _is_ollama_url("https://api.deepseek.com")


def test_ast_guard_blocks_dangerous_imports():
    assert validate_python("import os") is not None
    assert validate_python("from subprocess import run") is not None
    assert validate_python("eval('1')") is not None
    assert validate_python("x = 1 + 2") is None
    assert validate_python("import csv\nprint('ok')") is None


def test_run_python_batch_blocked():
    result = run_python_batch("import os\nos.system('ls')")
    assert result["ok"] is False
    assert result["error_code"] == "BLOCKED"


def test_action_reversibility_tiers():
    assert classify_action("take_screenshot") == "REVERSIBLE"
    assert classify_action("run_shell") == "COMPENSATABLE"
    assert classify_action("gui_click") == "COMPENSATABLE"
    assert classify_action("mystery_tool") == "COMPENSATABLE"


def test_rollback_no_snapshot():
    result = rollback("definitely-not-a-run")
    assert result["ok"] is False
    assert result["error_code"] == "NO_SNAPSHOT"


def test_bestofn_single_run():
    result = BestOfN(1).run("task", lambda: None, lambda narratives: 0)
    assert result["state"] is None
    assert result["runs"] == 1


def test_skill_seed_and_index():
    ensure_seed_skills()
    skills = list_skills()
    assert any(s["slug"] == "pdf-to-csv" for s in skills)
    assert "pdf-to-csv" in skill_index()


def test_tracer_emission(tmp_path, monkeypatch):
    import src.telemetry as telemetry
    monkeypatch.setattr(telemetry, "TRACES_DIR", tmp_path)
    tracer = Tracer("run123")
    tracer.span("PLANNER", {"role": "PLANNER"})
    spans = read_trace("run123")
    assert len(spans) == 1
    assert spans[0]["name"] == "PLANNER"


def test_health_schema():
    client = TestClient(app)
    body = client.get("/api/health").json()
    for key in ("desktop_ready", "novnc_ok", "in_container", "active_model", "provider_url_host", "ws_clients"):
        assert key in body


def test_novnc_proxy_route_wired():
    client = TestClient(app)
    r = client.get("/novnc/vnc.html")
    assert r.status_code in (200, 502)


def test_rollback_api_404():
    client = TestClient(app)
    assert client.post("/api/rollback").status_code == 404


def test_traces_and_skills_endpoints():
    client = TestClient(app)
    assert client.get("/api/traces").status_code == 200
    assert client.get("/api/skills").status_code == 200


def test_transcribe_endpoint_exists():
    client = TestClient(app)
    assert client.post("/api/transcribe").status_code in (400, 501)


def test_events_and_mute_endpoints():
    client = TestClient(app)
    assert client.get("/api/events").status_code == 200
    r = client.post("/api/audio/mute", json={"mute": None})
    assert r.status_code in (200, 501)
