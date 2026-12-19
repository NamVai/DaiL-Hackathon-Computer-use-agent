import subprocess
import sys
from pathlib import Path


def run_task(task: str) -> int:
    completed = subprocess.run([sys.executable, "-m", "src.cli", task])
    return completed.returncode


def main() -> int:
    tasks = [
        "Create ~/Desktop/hackathon/notes.txt containing a short hackathon note",
        "Open xcalc and verify it can display 17 * 23 = 391",
        "Read fake PDF invoices in ~/Downloads and create invoices.csv in ~/Desktop",
    ]
    failed = 0
    for task in tasks:
        print(f"SMOKE_TASK: {task}")
        failed += run_task(task) != 0
    print("PASS" if failed == 0 else f"FAIL: {failed} smoke tasks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
