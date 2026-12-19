"""Cost/token/latency telemetry tests."""

from src.config import get_settings
from src.metrics import UsageTracker, estimate_cost_usd


def test_estimate_cost_local_zero():
    assert estimate_cost_usd(1000, 0, 100, is_local=True) == 0.0


def test_estimate_cost_cache_discount():
    miss = estimate_cost_usd(1000, 0, 100)
    hit = estimate_cost_usd(1000, 1000, 100)
    assert hit < miss


def test_estimate_cost_component_math():
    s = get_settings()
    expected = 1000 * s.cached_cost_per_1m / 1_000_000.0
    assert abs(estimate_cost_usd(1000, 1000, 0) - expected) < 1e-9


def test_tracker_accumulates():
    t = UsageTracker()
    t.reset_run()
    t.record_call(role="PLANNER", model="m", prompt_tokens=100, cached_tokens=40, completion_tokens=20, latency_ms=500)
    t.record_call(role="EXECUTOR", model="m", prompt_tokens=200, cached_tokens=0, completion_tokens=30, latency_ms=1500)
    run = t.summary()["run"]
    assert run["prompt_tokens"] == 300
    assert run["cached_tokens"] == 40
    assert run["completion_tokens"] == 50
    assert run["calls"] == 2
    assert run["latency_ms"] == 2000
    assert run["avg_latency_ms"] == 1000.0
    assert run["cost_usd"] > 0


def test_usage_api():
    from fastapi.testclient import TestClient
    from src.server import app
    client = TestClient(app)
    r = client.get("/api/usage")
    assert r.status_code == 200
    body = r.json()
    assert "run" in body and "session" in body and "recent" in body
