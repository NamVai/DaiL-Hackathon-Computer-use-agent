from .json_utils import extract_json
from ..llm import get_client_for_role
from ..skills import skill_index
from ..state import Verdict
from ..tools import VERIFIER_TOOLS, inspect_file, run_readonly_shell


class Verifier:
    def __init__(self, llm=None):
        self.llm = llm or get_client_for_role("verifier")
        self.system = (
            "You are the Verifier role: a strictly read-only auditor. "
            "Use only read-only tools. Return strict JSON "
            '{"verdict":"PASS|FAIL|NEEDS_USER","evidence":"..."}.\n'
            f"{skill_index()}"
        )

    def verify(self, criteria: str, sandbox, browser, sensor_report=None, original_task: str | None = None) -> Verdict:
        crop_note = ""
        if sensor_report is not None:
            crop_note = (
                f" click_crop_before={sensor_report.click_crop_before} "
                f"click_crop_after={sensor_report.click_crop_after}"
            )
        prompt = (
            "Read-only audit. "
            f"Original task: {original_task or criteria}. "
            f"Criteria: {criteria}. "
            f"Sensor report: {sensor_report.model_dump_json() if sensor_report is not None else 'none'}. "
            f"Zoomed click crops:{crop_note or ' none'}. "
            'Return strict JSON {"verdict":"PASS|FAIL|NEEDS_USER","evidence":"..."}.'
        )
        response = self.llm.chat(
            [
                {"role": "system", "content": self.system},
                {"role": "user", "content": prompt},
            ],
            tools=VERIFIER_TOOLS,
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        evidence = []
        for call in tool_calls:
            name = call.function.name
            args = extract_json(call.function.arguments or "{}")
            if name == "inspect_file":
                result = inspect_file(args["path"])
            elif name == "browser_read":
                result = browser.read()
            elif name == "run_readonly_shell":
                result = run_readonly_shell(args["command"])
            elif name == "take_screenshot":
                result = {"ok": True, "error_code": None, "summary": "screenshot", "output": sandbox.take_screenshot()}
            elif name == "submit_verdict":
                return Verdict(verdict=args["verdict"], evidence=args["evidence"])
            else:
                result = {"ok": False, "error_code": "BLOCKED", "summary": "mutating or unknown tool blocked", "output": ""}
            evidence.append(result)
        text = getattr(message, "content", "") or ""
        try:
            data = extract_json(text)
            return Verdict(verdict=str(data["verdict"]).upper(), evidence=str(data["evidence"]))
        except (ValueError, KeyError):
            return Verdict(
                verdict="FAIL",
                evidence=text[:4000] or "Verifier returned no valid verdict",
            )
