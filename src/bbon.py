from typing import Any, Callable

from .config import get_settings


class BestOfN:
    """Optional bBoN wide scaling.

    Runs N isolated workspace rollouts *sequentially* (so `:99` GUI actions never
    collide) and lets a max-effort Judge select the best verified Behavior
    Narrative. ``n=1`` (default) collapses to a single run.
    """

    def __init__(self, n: int | None = None):
        self.n = n if n is not None else get_settings().parallel_n

    @staticmethod
    def _summarize(state: Any) -> str:
        if state is None:
            return ""
        lessons = " ".join(state.lessons_this_run or [])
        evidence = " ".join(e.message for e in (state.events or []) if e.tag in ("VERIFIER", "REPLANNER"))
        return f"status={state.status.value}; lessons={lessons}; {evidence}"[:4000]

    def run(self, task: str, runner: Callable[[], Any], judge: Callable[[list[dict]], int]) -> dict:
        if self.n <= 1:
            state = runner()
            return {"state": state, "winner": 0, "runs": 1, "narratives": [self._summarize(state)]}
        narratives: list[dict] = []
        for i in range(self.n):
            state = runner()
            narratives.append({"index": i, "state": state, "narrative": self._summarize(state)})
        winner = judge(narratives)
        return {
            "state": narratives[winner]["state"],
            "winner": winner,
            "runs": self.n,
            "narratives": [n["narrative"] for n in narratives],
        }


def default_judge(narratives: list[dict]) -> int:
    """Max-effort Judge: prefer SUCCESS deterministically, else ask the LLM, else first."""
    from .agents.json_utils import extract_json
    from .llm import get_client_for_role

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