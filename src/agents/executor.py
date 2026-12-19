from .guardian import Guardian
from .json_utils import extract_json
from ..llm import get_client_for_role
from ..tools import EXECUTOR_TOOLS, launch_app, run_python_batch
from ..safety import check_stop, classify_action, request_confirmation
from ..rollback import snapshot_touched_files


class Executor:
    def __init__(self, llm=None, guardian=None):
        self.llm = llm or get_client_for_role("executor")
        self.guardian = guardian or Guardian()

    def _guardian_gate(self, name: str, args: dict, state) -> dict | None:
        """Run every proposed tool call past the Guardian reasoning agent.

        Returns a blocking result dict (SECURITY_BLOCKED / NEEDS_CONFIRMATION) or None
        when the action is cleared to run.
        """
        try:
            verdict = self.guardian.review(name, args, getattr(state, "task", "") or "")
        except Exception:
            verdict = None
        if verdict is None:
            return None
        if verdict.decision == "BLOCK":
            return {
                "ok": False,
                "error_code": "SECURITY_BLOCKED",
                "summary": f"Guardian BLOCKED {name} ({verdict.risk}): {verdict.reason}",
                "output": "",
            }
        if verdict.decision == "CONFIRM":
            approved = request_confirmation(f"Guardian review ({verdict.risk}): {verdict.reason or name}")
            if not approved:
                return {
                    "ok": False,
                    "error_code": "NEEDS_CONFIRMATION",
                    "summary": f"Guardian requires confirmation for {name}: {verdict.reason}",
                    "output": "",
                }
        return None

    def execute(self, step, state, sandbox, browser, screenshot=None) -> dict:
        check_stop()
        prompt = (
            f"Execute subtask {step.id}: {step.description}. "
            f"Verify by: {step.verify_criteria}. Use tools only if needed. Call step_done when complete."
        )
        system = (
            "You are the Executor role of a desktop computer-use agent on Ubuntu display :99. "
            "To open/launch a DESKTOP APP, call the open_app tool with the app name "
            "(calculator, browser, music, calendar, libreoffice, calc, terminal, files, pong, phantom) "
            "— do NOT probe for binaries with shell commands. "
            "Use run_shell for simple file/text tasks, run_python_batch for PDF/CSV/DOCX, "
            "browser_action for web pages, gui_* for mouse/keyboard. Keep commands simple and deterministic.\n"
            "Reason before each action: state the goal, choose the smallest tool call that achieves it, and verify the result in its output. "
            "For data files, read the header line or README first and use the exact column names — never guess them. "
            "A Guardian safety agent reviews every tool call: if a result carries SECURITY_BLOCKED or NEEDS_CONFIRMATION, "
            "do NOT retry the same action by another route — report the block in step_done and stop."
        )
        user_content = prompt
        if screenshot:
            try:
                part = self.llm.image_part(screenshot)
                user_content = [
                    {"type": "text", "text": prompt + " The attached image is the CURRENT screen — inspect it before acting."},
                    part,
                ]
            except Exception:
                user_content = prompt
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ]
        try:
            response = self.llm.chat(messages, tools=EXECUTOR_TOOLS)
        except Exception:
            if isinstance(user_content, list):
                # Provider rejected multimodal content — retry text-only.
                messages[1] = {"role": "user", "content": prompt}
                response = self.llm.chat(messages, tools=EXECUTOR_TOOLS)
            else:
                raise
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        results = []
        for call in tool_calls:
            check_stop()
            name = call.function.name
            args = extract_json(call.function.arguments or "{}")
            result = self._dispatch(name, args, step, state, sandbox, browser)
            results.append({"tool_call_id": getattr(call, "id", ""), "name": name, "result": result})
        if not tool_calls:
            results.append({"tool_call_id": "", "name": "text", "result": {"ok": True, "error_code": None, "summary": "LLM returned no tool call", "output": getattr(message, "content", "") or ""}})
        return {"calls": results, "message": getattr(message, "content", "") or ""}

    def _dispatch(self, name: str, args: dict, step, state, sandbox, browser) -> dict:
        # Guardian reasoning safety review runs before ANY tool executes.
        blocked = self._guardian_gate(name, args, state)
        if blocked is not None:
            return blocked

        tier = classify_action(name)
        run_id = getattr(state, "run_id", "") or "run"
        step_id = str(step.id)

        # COMPENSATABLE actions get an automatic undo snapshot before execution.
        if tier == "COMPENSATABLE":
            try:
                snapshot_touched_files(run_id, step_id)
            except Exception:
                pass
        elif tier == "IRREVERSIBLE":
            approved = request_confirmation(f"Irreversible action: {name}")
            if not approved:
                return {"ok": False, "error_code": "NEEDS_CONFIRMATION", "summary": "irreversible action blocked pending confirmation", "output": ""}

        if name == "open_app":
            return launch_app(args.get("app", ""))
        if name == "run_shell":
            return sandbox.run_shell(args.get("command", ""), int(args.get("timeout", 30)))
        if name == "run_python_batch":
            return run_python_batch(args.get("code", ""))
        if name == "take_screenshot":
            path = sandbox.take_screenshot()
            fname = args.get("filename")
            if fname:
                try:
                    import shutil as _shutil
                    from pathlib import Path as _Path
                    dest = _Path.home() / "Desktop" / _Path(str(fname)).name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    _shutil.copy2(path, dest)
                    return {"ok": True, "error_code": None, "summary": f"screenshot saved to {dest}", "output": str(dest)}
                except Exception:
                    pass
            return {"ok": True, "error_code": None, "summary": "screenshot captured", "output": path}
        if name == "gui_click":
            return sandbox.click_with_crops(int(args["x"]), int(args["y"]))
        if name == "gui_type":
            return sandbox.gui_type(args["text"])
        if name == "gui_hotkey":
            return sandbox.gui_hotkey(args["keys"])
        if name == "gui_scroll":
            return sandbox.gui_scroll(args["direction"], int(args.get("amount", 3)))
        if name == "browser_action":
            return self._browser_action(args, browser)
        if name == "ask_user_confirm":
            return {"ok": True, "error_code": None, "summary": "confirmation requested", "output": args.get("reason", "")}
        if name == "step_done":
            return {"ok": True, "error_code": None, "summary": "step done", "output": args.get("summary", "")}
        return {"ok": False, "error_code": "UNKNOWN_TOOL", "summary": f"unknown tool {name}", "output": ""}

    def _browser_action(self, args: dict, browser) -> dict:
        action = args.get("action", "")
        if action == "goto":
            return browser.goto(args.get("target", ""))
        if action == "click":
            return browser.click(args.get("target", ""))
        if action == "type":
            return browser.type(args.get("target", ""), args.get("text", ""))
        if action == "read":
            return browser.read()
        if action == "snapshot":
            return browser.snapshot()
        if action == "click_ref":
            sid = args.get("snapshot_id")
            return browser.click_ref(args.get("ref", ""), int(sid) if sid is not None else None)
        return {"ok": False, "error_code": "INVALID_ACTION", "summary": "unsupported browser action", "output": ""}
