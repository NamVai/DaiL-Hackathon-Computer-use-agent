import sys

from .orchestrator import Orchestrator
from . import safety


def main() -> int:
    task = " ".join(sys.argv[1:]).strip()
    if not task:
        print("Usage: python -m src.cli \"your task\"")
        return 2
    state = Orchestrator().run(task)
    for event in state.events:
        print(f"[{event.role}] {event.tag}: {event.message}")
    print(f"[RESULT] {state.status.value}")
    return 0 if state.status.value == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
