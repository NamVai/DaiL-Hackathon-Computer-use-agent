import sys

from . import safety
from .agents.json_utils import extract_json
from .bbon import BestOfN
from .config import get_settings
from .llm import get_client_for_role
from .orchestrator import Orchestrator


def _parse_args(argv: list[str]) -> dict:
    args = {"task": [], "parallel_n": None}
    i = 0
    while i < len(argv):
        if argv[i] == "--parallel-n" and i + 1 < len(argv):
            try:
                args["parallel_n"] = int(argv[i + 1])
            except ValueError:
                pass
            i += 2
            continue
        args["task"].append(argv[i])
        i += 1
    return args


def _judge(narratives: list[dict]) -> int:
    """Pick the best verified Behavior Narrative. Prefer SUCCESS deterministically."""
    for n in narratives:
        state = n.get("state")
        if state is not None and getattr(state, "status", None) is not None and state.status.value == "SUCCESS":
            return n["index"]
    llm = get_client_for_role("replanner")
    options = "\n".join(f"[{n['index']}] {n['narrative'][:800]}" for n in narratives)
    prompt = f"Pick the best completed behavior narrative by index. Return JSON {{\"index\": <int>}}.\n{options}"
    try:
        response = llm.chat([{"role": "user", "content": prompt}])
        data = extract_json(response.choices[0].message.content or "")
        idx = int(data.get("index", 0))
        if 0 <= idx < len(narratives):
            return idx
    except Exception:
        pass
    return narratives[0]["index"]


def main() -> int:
    args = _parse_args(sys.argv[1:])
    task = " ".join(args["task"]).strip()
    if not task:
        print('Usage: python -m src.cli [--parallel-n N] "your task"')
        return 2
    n = args["parallel_n"] or get_settings().parallel_n
    bbon = BestOfN(n)
    result = bbon.run(task, lambda: Orchestrator().run(task), _judge)
    state = result["state"]
    try:
        from .session import session
        session.record(task, state.status.value, getattr(state, "steps_used", 0), 0.0)
    except Exception:
        pass
    for event in state.events:
        print(f"[{event.role}] {event.tag}: {event.message}")
    print(f"[RESULT] {state.status.value}")
    return 0 if state.status.value == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
