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
            "Be rigorous and evidence-driven: never assume success without proof (file contents, command output, "
            "sensor/screenshot evidence). If evidence contradicts the claim, return FAIL and cite the mismatch. "
            "If the task is only partially complete, return FAIL and say what is missing. "
            "Use NEEDS_USER only when a human decision is genuinely required.\n"
            f"{skill_index()}"
        )

    def _run_tool(self, name: str, args: dict, sandbox, browser):
        try:
            if name == "inspect_file":
                return inspect_file(args.get("path", ""))
            if name == "browser_read":
                return browser.read()
            if name == "run_readonly_shell":
                return run_readonly_shell(args.get("command", ""))
            if name == "take_screenshot":
                return {"ok": True, "error_code": None, "summary": "screenshot", "output": sandbox.take_screenshot()}
            return {"ok": False, "error_code": "BLOCKED", "summary": "mutating or unknown tool blocked", "output": ""}
        except Exception as exc:
            return {"ok": False, "error_code": "ERROR", "summary": f"tool {name} failed", "output": str(exc)}

    def verify(self, criteria: str, sandbox, browser, sensor_report=None, original_task: str | None = None, screenshot: str | None = None) -> Verdict:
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
            'Return strict JSON {"verdict":"PASS|FAIL|NEEDS_USER","evidence":"..."}. '
            "You MAY call read-only tools first, then you MUST finish with a verdict."
        )
        user_content = prompt
        if screenshot:
            try:
                part = self.llm.image_part(screenshot)
                user_content = [
                    {"type": "text", "text": prompt + " The attached image is the CURRENT screen — use it as visual evidence."},
                    part,
                ]
            except Exception:
                user_content = prompt
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": user_content},
        ]
        tool_notes: list[str] = []
        for attempt in range(4):
            last = attempt == 3
            if last:
                # Final attempt: clean text-only conversation (no tools) so the model must
                # answer with the JSON verdict instead of making another tool call.
                notes = "\n".join(tool_notes[-4:])
                ask = prompt + (("\nTool outputs:\n" + notes) if notes else "") + "\nReturn ONLY strict JSON now."
                ask_content = [{"type": "text", "text": ask}] + user_content[1:] if isinstance(user_content, list) else ask
                messages = [
                    {"role": "system", "content": self.system},
                    {"role": "user", "content": ask_content},
                ]
            try:
                response = self.llm.chat(messages, tools=None if last else VERIFIER_TOOLS)
            except Exception:
                if isinstance(messages[1].get("content"), list):
                    # Provider rejected multimodal content — retry text-only.
                    messages[1] = {"role": "user", "content": prompt}
                    continue
                raise
            message = response.choices[0].message
            tool_calls = getattr(message, "tool_calls", None) or []
            if tool_calls and not last:
                messages.append({
                    "role": "assistant",
                    "content": getattr(message, "content", "") or "",
                    "tool_calls": [
                        {"id": getattr(c, "id", ""), "type": "function",
                         "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
                        for c in tool_calls
                    ],
                })
                for call in tool_calls:
                    name = call.function.name
                    try:
                        args = extract_json(call.function.arguments or "{}")
                    except ValueError:
                        args = {}
                    if name == "submit_verdict":
                        return Verdict(verdict=str(args.get("verdict", "FAIL")).upper(), evidence=str(args.get("evidence", "")))
                    result = self._run_tool(name, args, sandbox, browser)
                    tool_notes.append(f"{name}: {str(result)[:500]}")
                    messages.append({"role": "tool", "tool_call_id": getattr(call, "id", ""), "content": str(result)[:4000]})
                continue
            text = getattr(message, "content", "") or ""
            try:
                data = extract_json(text)
                if isinstance(data, dict) and "verdict" in data:
                    return Verdict(verdict=str(data["verdict"]).upper(), evidence=str(data.get("evidence", "")))
            except ValueError:
                pass
            if last:
                break
            messages.append({"role": "assistant", "content": text or " "})
            messages.append({"role": "user", "content": 'Return ONLY strict JSON {"verdict":"PASS|FAIL|NEEDS_USER","evidence":"..."}. No prose.'})
        return Verdict(verdict="FAIL", evidence="Verifier produced no valid verdict")
