"""Persistent session memory + a tiny Empirical-Bayes app-focus belief.

Remembers recent tasks and the last opened app so follow-up commands (e.g.
"50000+95000" right after "Open calculator") are understood in context.
"""

import json
import time
from pathlib import Path
from threading import Lock

SESSION_PATH = Path("/app/data/session.json")
if not SESSION_PATH.parent.exists():
    SESSION_PATH = Path("data/session.json")

_lock = Lock()


class SessionMemory:
    def __init__(self):
        self.history: list[dict] = []
        self.last_app: str | None = None
        self.last_task: str | None = None
        self.last_calc: str | None = None
        self.app_counts: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        try:
            if SESSION_PATH.exists():
                data = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
                self.history = data.get("history", [])[-20:]
                self.last_app = data.get("last_app")
                self.last_task = data.get("last_task")
                self.last_calc = data.get("last_calc")
                self.app_counts = data.get("app_counts", {})
        except Exception:
            pass

    def _save(self) -> None:
        try:
            SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
            SESSION_PATH.write_text(
                json.dumps({
                    "history": self.history[-20:],
                    "last_app": self.last_app,
                    "last_task": self.last_task,
                    "last_calc": self.last_calc,
                    "app_counts": self.app_counts,
                }),
                encoding="utf-8",
            )
        except Exception:
            pass

    def set_last_calc(self, value: str | None) -> None:
        if not value:
            return
        with _lock:
            self.last_calc = str(value)
            self._save()

    def set_last_app(self, app: str | None) -> None:
        if not app:
            return
        with _lock:
            key = str(app).strip().lower()
            self.last_app = key
            self.app_counts[key] = self.app_counts.get(key, 0) + 1
            self._save()

    def record(self, task: str, status: str, steps: int = 0, elapsed_s: float = 0.0) -> None:
        with _lock:
            self.history.append({
                "ts": time.time(),
                "task": task[:160],
                "status": status,
                "steps": int(steps),
                "elapsed_s": round(float(elapsed_s), 2),
            })
            self.history = self.history[-20:]
            self.last_task = task[:160]
            self._save()

    def app_confidence(self, app: str) -> float:
        """Empirical-Bayes (Beta(1,1)) posterior mean P(focus is `app`)."""
        key = str(app).strip().lower()
        with _lock:
            total = sum(self.app_counts.values())
            count = self.app_counts.get(key, 0)
        return (count + 1.0) / (total + 2.0)

    def recent_context(self, n: int = 4) -> str:
        with _lock:
            hist = list(self.history[-n:])
            last_app = self.last_app
        if not hist and not last_app:
            return ""
        parts = []
        if last_app:
            parts.append(f"last opened app is the {last_app} (confidence {self.app_confidence(last_app):.2f})")
        if hist:
            recent = "; ".join(f"'{h['task'][:60]}' [{h['status']}]" for h in hist)
            parts.append(f"recent tasks: {recent}")
        return " | ".join(parts)

    def snapshot(self) -> dict:
        with _lock:
            return {
                "last_app": self.last_app,
                "last_task": self.last_task,
                "app_counts": dict(self.app_counts),
                "history": list(self.history[-10:]),
            }


session = SessionMemory()
