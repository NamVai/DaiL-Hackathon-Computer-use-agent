import shutil
from pathlib import Path

from .safety import classify_action as classify

UNDO_ROOT = Path("/home/agent/.agent_undo")
if not Path("/home/agent").exists():
    UNDO_ROOT = Path(".agent_undo")

WORKSPACE_ROOTS = (Path("/home/agent/Desktop"), Path("/home/agent/Downloads"))


def snapshot_touched_files(run_id: str, step: str) -> str:
    """Back up workspace files so a COMPENSATABLE action can be rolled back."""
    dest_root = UNDO_ROOT / run_id / step
    dest_root.mkdir(parents=True, exist_ok=True)
    for src in WORKSPACE_ROOTS:
        if not src.exists():
            continue
        for path in src.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(src)
            dest = dest_root / src.name / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    return str(dest_root)


def rollback(run_id: str, step: str | None = None) -> dict:
    base = UNDO_ROOT / run_id
    if not base.exists():
        return {"ok": False, "error_code": "NO_SNAPSHOT", "summary": "no rollback snapshot for run", "output": ""}
    if step:
        snapshots = [base / step]
    else:
        snapshots = sorted(base.iterdir(), key=lambda p: p.name, reverse=True)
    snapshots = [p for p in snapshots if p.exists()]
    if not snapshots:
        return {"ok": False, "error_code": "NO_SNAPSHOT", "summary": "no rollback snapshot", "output": ""}
    target = snapshots[0]
    restored = 0
    for top in target.iterdir():
        src_top = Path("/home/agent") / top.name
        for src in top.rglob("*"):
            if not src.is_file():
                continue
            rel = src.relative_to(top)
            dest = src_top / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            restored += 1
    return {"ok": True, "error_code": None, "summary": f"rolled back {restored} files", "output": str(target)}


def last_snapshot(run_id: str) -> str | None:
    base = UNDO_ROOT / run_id
    if not base.exists():
        return None
    snaps = sorted(base.iterdir(), key=lambda p: p.name, reverse=True)
    return snaps[0].name if snaps else None