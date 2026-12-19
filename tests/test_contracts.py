from fastapi.testclient import TestClient

from src.server import app
from src.state import AgentState, Event, PlanStep, SensorReport, Verdict


def test_pydantic_contracts():
    state = AgentState(task="test")
    assert state.status.value == "RUNNING"
    assert Event(type="event", role="PLANNER", tag="PLANNER").role == "PLANNER"
    assert PlanStep(id="1", description="test", verify_criteria="test", tool_tier="shell")
    assert SensorReport()
    assert Verdict(verdict="PASS", evidence="ok")


def test_routes_and_ui_contract():
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.post("/api/transcribe").status_code in (400, 501)
    assert client.post("/api/stop").status_code == 200
    html = client.get("/").text
    for route in ("'/api/task'", "'/api/stop'", "'/api/confirm'", "'/api/reset-fixtures'", "/ws"):
        assert route in html or route.strip("'") in html
