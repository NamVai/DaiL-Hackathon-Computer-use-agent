"""Live token / time / estimated-cost telemetry.

No core agent logic lives here — it is a thin, thread-safe accumulation layer
used by ``src.llm`` (record each call), ``src.orchestrator`` (inject live numbers
into WS events), and ``src.server`` (expose ``GET /api/usage`` + persist runs).
"""

import json
import time
from pathlib import Path
from threading import Lock

from .config import get_settings

USAGE_LOG_PATH = Path("/app/data/usage_log.jsonl")
if not USAGE_LOG_PATH.parent.exists():
    USAGE_LOG_PATH = Path("data/usage_log.jsonl")

_lock = Lock()


def estimate_cost_usd(prompt_tokens, cached_tokens, completion_tokens, is_local=False) -> float:
    """Estimated USD cost. Local providers are always $0.00."""
    if is_local:
        return 0.0
    s = get_settings()
    prompt = max(0, int(prompt_tokens))
    cached = min(max(0, int(cached_tokens)), prompt)  # cached can never exceed prompt
    completion = max(0, int(completion_tokens))
    return (
        (prompt - cached) * s.input_cost_per_1m
        + cached * s.cached_cost_per_1m
        + completion * s.output_cost_per_1m
    ) / 1_000_000.0


def _zero() -> dict:
    return {
        "prompt_tokens": 0,
        "cached_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "cost_usd": 0.0,
        "cost_inr": 0.0,
        "calls": 0,
        "latency_ms": 0.0,
    }


class UsageTracker:
    def __init__(self):
        self.run = _zero()
        self.session = _zero()
        self.calls: list[dict] = []
        self.started_at = time.time()
        self.run_started_at = self.started_at

    def reset_run(self) -> None:
        with _lock:
            self.run = _zero()
            self.calls = []
            self.run_started_at = time.time()

    def record_call(
        self,
        *,
        role: str = "",
        model: str = "",
        prompt_tokens: int = 0,
        cached_tokens: int = 0,
        completion_tokens: int = 0,
        reasoning_tokens: int = 0,
        latency_ms: float = 0.0,
        step: int = 0,
        is_local: bool = False,
    ) -> dict:
        cost_usd = estimate_cost_usd(prompt_tokens, cached_tokens, completion_tokens, is_local)
        s = get_settings()
        entry = {
            "role": role,
            "model": model,
            "step": int(step),
            "prompt_tokens": int(prompt_tokens),
            "cached_tokens": int(cached_tokens),
            "completion_tokens": int(completion_tokens),
            "reasoning_tokens": int(reasoning_tokens),
            "latency_ms": round(float(latency_ms), 1),
            "cost_usd": round(cost_usd, 6),
            "cost_inr": round(cost_usd * s.usd_to_inr_rate, 6),
        }
        with _lock:
            self.calls.append(entry)
            for key in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens"):
                self.run[key] += entry[key]
                self.session[key] += entry[key]
            self.run["calls"] += 1
            self.session["calls"] += 1
            self.run["latency_ms"] += float(latency_ms)
            self.session["latency_ms"] += float(latency_ms)
            self.run["cost_usd"] += cost_usd
            self.session["cost_usd"] += cost_usd
            self.run["cost_inr"] = self.run["cost_usd"] * s.usd_to_inr_rate
            self.session["cost_inr"] = self.session["cost_usd"] * s.usd_to_inr_rate
        return entry

    def summary(self) -> dict:
        s = get_settings()
        with _lock:
            run = dict(self.run)
            session = dict(self.session)
        run["avg_latency_ms"] = round(run["latency_ms"] / run["calls"], 1) if run["calls"] else 0.0
        session["avg_latency_ms"] = round(session["latency_ms"] / session["calls"], 1) if session["calls"] else 0.0
        run["elapsed_s"] = round(time.time() - self.run_started_at, 2)
        run["is_local"] = s.is_ollama
        run["usd_to_inr_rate"] = s.usd_to_inr_rate
        with _lock:
            recent_calls = list(self.calls[-50:])
        return {"run": run, "session": session, "calls": recent_calls}


tracker = UsageTracker()


def log_run(entry: dict) -> None:
    """Append one completed run as a single JSON line (never logs secrets)."""
    with _lock:
        USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with USAGE_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_log(limit: int = 20) -> list[dict]:
    if not USAGE_LOG_PATH.exists():
        return []
    rows: list[dict] = []
    for line in USAGE_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-limit:][::-1]  # newest first
