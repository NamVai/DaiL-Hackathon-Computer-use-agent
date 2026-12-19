import json
import time
import uuid
from pathlib import Path

TRACES_DIR = Path("/app/data/traces")
if not TRACES_DIR.exists():
    TRACES_DIR = Path("data/traces")


class Tracer:
    """Minimal OTel GenAI-style JSONL span emitter (no external deps)."""

    def __init__(self, run_id: str | None = None):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.path = TRACES_DIR / f"{self.run_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def span(self, name: str, attributes: dict | None = None, status: str = "ok") -> None:
        record = {
            "timestamp": time.time(),
            "run_id": self.run_id,
            "name": name,
            "status": status,
            "attributes": attributes or {},
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def list_traces() -> list[dict]:
    traces: list[dict] = []
    if not TRACES_DIR.exists():
        return traces
    for path in sorted(TRACES_DIR.glob("*.jsonl")):
        traces.append({"run_id": path.stem, "path": str(path), "size": path.stat().st_size})
    return traces


def read_trace(run_id: str) -> list[dict]:
    path = TRACES_DIR / f"{run_id}.jsonl"
    if not path.exists():
        return []
    records: list[dict] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records