from .json_utils import extract_json
from ..llm import get_client_for_role
from ..tools import EXECUTOR_TOOLS
from ..safety import risky_command, request_confirmation


class Executor:
    def __init__(self, llm=None):
        self.llm = llm or get_client_for_role("executor")

    def execute(self, step, state, sandbox, browser) -> dict:
        prompt = (
            f"Execute subtask {step.id}: {step.description}. "
            f"Verify by: {step.verify_criteria}. Use tools only if needed. Call step_done when complete."
        )
        response = self.llm.chat(
            [{"role": "user", "content": prompt}],
            tools=EXECUTOR_TOOLS,
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        results = []
        for call in tool_calls:
            name = call.function.name
            args = extract_json(call.function.arguments or "{}")
            if name == "run_shell":
                command = args.get("command", "")
                if risky_command(command):
                    approved = request_confirmation(f"Run risky command: {command}")
                    if not approved:
                        result = {"ok": False, "error_code": "NEEDS_CONFIRMATION", "summary": "destructive command blocked pending confirmation", "output": ""}
                    else:
                        result = sandbox.run_shell(command, int(args.get("timeout", 30)))
                else:
                    result = sandbox.run_shell(command, int(args.get("timeout", 30)))
            elif name == "take_screenshot":
                result = {"ok": True, "error_code": None, "summary": "screenshot captured", "output": sandbox.take_screenshot()}
            elif name == "gui_click":
                result = sandbox.gui_click(int(args["x"]), int(args["y"]))
            elif name == "gui_type":
                result = sandbox.gui_type(args["text"])
            elif name == "gui_hotkey":
                result = sandbox.gui_hotkey(args["keys"])
            elif name == "gui_scroll":
                result = sandbox.gui_scroll(args["direction"], int(args.get("amount", 3)))
            elif name == "browser_action":
                action = args["action"]
                if action == "goto":
                    result = browser.goto(args["target"])
                elif action == "click":
                    result = browser.click(args["target"])
                elif action == "type":
                    result = browser.type(args["target"], args.get("text", ""))
                elif action == "read":
                    result = browser.read()
                else:
                    result = {"ok": False, "error_code": "INVALID_ACTION", "summary": "unsupported browser action", "output": ""}
            elif name == "step_done":
                result = {"ok": True, "error_code": None, "summary": "step done", "output": args["summary"]}
            else:
                result = {"ok": False, "error_code": "UNKNOWN_TOOL", "summary": f"unknown tool {name}", "output": ""}
            results.append({"tool_call_id": getattr(call, "id", ""), "name": name, "result": result})
        if not tool_calls:
            results.append({"tool_call_id": "", "name": "text", "result": {"ok": True, "error_code": None, "summary": "LLM returned no tool call", "output": getattr(message, "content", "") or ""}})
        return {"calls": results, "message": getattr(message, "content", "") or ""}
