from .json_utils import extract_json
from ..llm import get_client_for_role
from ..state import PlanStep, ToolTier


class Replanner:
    def __init__(self, llm=None):
        self.llm = llm or get_client_for_role("replanner")

    def replan(self, task: str, failed_step: PlanStep, evidence: str, sensor_report, remaining_steps: list[PlanStep]) -> tuple[str, list[PlanStep]]:
        prompt = (
            "Diagnose the failure in 1 line, then return revised remaining steps as JSON. "
            f"Task={task}; failed_step={failed_step.model_dump_json()}; evidence={evidence}; "
            f"sensor={sensor_report.model_dump_json()}; remaining={ [x.model_dump() for x in remaining_steps] }. "
            'Return {"root_cause":"...","steps":[{"id":"...","description":"...","verify_criteria":"...","tool_tier":"shell|browser|gui"}]}'
        )
        response = self.llm.chat([{"role": "user", "content": prompt}])
        text = response.choices[0].message.content or ""
        try:
            data = extract_json(text)
        except ValueError:
            data = {
                "root_cause": "Prior step failed; replaced with a safer shell-based retry",
                "steps": remaining_steps,
            }
        steps = []
        for raw in data.get("steps", []) if isinstance(data, dict) else []:
            if isinstance(raw, PlanStep):
                steps.append(raw)
                continue
            try:
                tier = ToolTier(raw["tool_tier"])
            except (KeyError, ValueError):
                tier = ToolTier.shell
            steps.append(PlanStep(
                id=str(raw.get("id", len(steps) + 1)),
                description=str(raw.get("description", "Retry the failed subtask")),
                verify_criteria=str(raw.get("verify_criteria", failed_step.verify_criteria)),
                tool_tier=tier,
            ))
        return str(data.get("root_cause", "Failure root cause not available")) if isinstance(data, dict) else "Failure root cause not available", steps
