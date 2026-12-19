from .json_utils import extract_json
from ..llm import get_client_for_role
from ..state import PlanStep, ToolTier


class Planner:
    def __init__(self, llm=None):
        self.llm = llm or get_client_for_role("planner")

    def plan(self, task: str, lessons: list[str] | None = None) -> list[PlanStep]:
        prompt = (
            "Create 2-6 concise subtasks as JSON. "
            'Return {"steps":[{"id":"1","description":"...","verify_criteria":"...","tool_tier":"shell|browser|gui"}]}.\n'
            f"Task: {task}\nLessons: {lessons or []}"
        )
        response = self.llm.chat([{"role": "user", "content": prompt}])
        text = response.choices[0].message.content or ""
        try:
            data = extract_json(text)
        except ValueError:
            data = {"steps": [{"id": "1", "description": task, "verify_criteria": "Task is completed and evidenced", "tool_tier": "shell"}]}
        steps = []
        for index, raw in enumerate(data.get("steps", [])[:6], 1):
            try:
                tier = ToolTier(raw["tool_tier"])
            except (KeyError, ValueError):
                tier = ToolTier.shell
            steps.append(PlanStep(
                id=str(raw.get("id", index)),
                description=str(raw.get("description", task)),
                verify_criteria=str(raw.get("verify_criteria", "The subtask is complete")),
                tool_tier=tier,
            ))
        return steps or [PlanStep(id="1", description=task, verify_criteria="Task is completed", tool_tier=ToolTier.shell)]
