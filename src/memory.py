import json
from pathlib import Path


MEMORY_PATH = Path("/app/data/memory.jsonl")
if not MEMORY_PATH.parent.exists():
    MEMORY_PATH = Path("data/memory.jsonl")


def append_lesson(text: str, path: str | Path | None = None) -> None:
    target = Path(path) if path else MEMORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"lesson": text}) + "\n")


def top_lessons(task: str, limit: int = 5, path: str | Path | None = None) -> list[str]:
    target = Path(path) if path else MEMORY_PATH
    if not target.exists():
        return []
    rows = []
    for line in target.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            rows.append(row.get("lesson", ""))
        except json.JSONDecodeError:
            continue
    terms = set(task.lower().split())
    ranked = sorted(rows, key=lambda text: sum(term in text.lower() for term in terms), reverse=True)
    return [text for text in ranked if text][:limit]
