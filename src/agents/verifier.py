from .json_utils import extract_json
from ..llm import get_client_for_role
from ..state import Verdict
from ..tools import VERIFIER_TOOLS, inspect_file, run_readonly_shell


class Verifier:
    def __init__(self, llm=None):
        self.llm = llm or get_client_for_role("verifier")

    def verify(self, criteria: str, sandbox, browser, sensor_report=None, original_task: str | None = None) -> Verdict:
        prompt = (
            "Read-only audit. "
            f"Original task: {original_task or criteria}. "
            f"Criteria: {criteria}. "
            f"Sensor report: {sensor_report.model_dump_json() if sensor_report is not None else 'none'}. "
            'Return strict JSON {"verdict":"PASS|FAIL|NEEDS_USER","evidence":"..."}.'
        )
        response = self.llm.chat(
            [{"role": "user", "content": prompt}],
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
