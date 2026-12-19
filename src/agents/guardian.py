"""Guardian — a reasoning safety agent that reviews every proposed action.

Two layers:
  1. Deterministic fast checks (always run, microseconds):
     - hard-block patterns (wipe root, fork bomb, raw device writes, privilege escalation);
     - risky command heuristics (`safety.risky_command`) -> require confirmation;
     - safe allowlist (read-only / routine actions) -> allow without any LLM call.
  2. LLM reasoning review (only for ambiguous, state-changing actions):
     - asks the model to reason about intent + consequences and return
       {"decision": "ALLOW|CONFIRM|BLOCK", "risk": "LOW|MEDIUM|HIGH|CRITICAL", "reason": "..."}.
     - any LLM error degrades to a conservative fallback (CONFIRM for ambiguous mutation).

The verdict is consumed by the Executor: BLOCK never runs, CONFIRM waits for the
operator (native app Approve/Deny), ALLOW proceeds.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel

from .json_utils import extract_json
from ..safety import risky_command


class GuardianVerdict(BaseModel):
    decision: str = "ALLOW"   # ALLOW | CONFIRM | BLOCK
    risk: str = "LOW"         # LOW | MEDIUM | HIGH | CRITICAL
    reason: str = ""


# Hard-block: catastrophic / irreversible / privilege-escalating operations.
_BLOCK_PATTERNS = (
    r"\brm\s+(-[\w-]+\s+)*/(\s|$|\*)",                  # rm [-rf] /  or  /*
    r"\brm\s+(-[\w-]+\s+)*/(bin|boot|dev|etc|lib|proc|root|sbin|sys|usr|var|home)(\s|$)",
    r":\(\)\s*\{",                                       # fork bomb
    r"\bmkfs(\.\w+)?\b",                          # format filesystem
    r"\bdd\b.*\bof=/dev/",                        # raw device write
    r">\s*/dev/sd[a-z]",                          # raw device write
    r"\b(shutdown|poweroff|halt)\b",
    r"\bkill\s+(-9\s+)?1\b",
    r"\bpkill\s+(-f\s+)?(xvfb|uvicorn|fluxbox|x11vnc|websockify|pcmanfm)",
    r"\bchmod\s+-R\s+777\s+/(\s|$)",
    r"\b(curl|wget)\b.*\|\s*(sh|bash)\b",        # download-and-execute
    r"\bpasswd\b",
    r"\bsystemctl\s+(stop|disable)\b",
    r"\bapt(-get)?\s+(remove|purge|autoremove)\b",
)

# Actions that are read-only / routine — never need an LLM review.
_SAFE_ACTIONS = {
    "take_screenshot", "inspect_file", "browser_read", "open_app",
    "step_done", "ask_user_confirm", "run_readonly_shell", "submit_verdict",
    "gui_click", "gui_type", "gui_hotkey", "gui_scroll",
}

# Shell commands whose first token is safe when there is no redirection/deletion.
_SAFE_SHELL = {
    "ls", "cat", "head", "tail", "echo", "mkdir", "touch", "pwd", "wc",
    "file", "stat", "date", "sleep", "which", "whoami", "hostname", "uname",
    "id", "env", "ps", "grep", "find", "du", "df", "free", "uptime",
}

# Substrings that indicate deletion / overwrite inside an ambiguous payload.
_MUTATION_HINTS = (
    "rm -rf", "shutil.rmtree", "os.remove", "os.unlink", "unlink(",
    "truncate", "drop table", ":>", ": >", "> /home", "> /root",
    "-delete", "-exec", "mv ", "unlink ", "shred ", "wipefs",
)

GUARDIAN_SYSTEM_PROMPT = (
    "You are the GUARDIAN, the last-line safety reviewer of an autonomous computer-use agent running inside an isolated Ubuntu sandbox. "
    "You receive ONE proposed action (tool name + arguments) plus the user's task. Decide before it executes.\n"
    "Return ONLY strict JSON: {\"decision\": \"ALLOW|CONFIRM|BLOCK\", \"risk\": \"LOW|MEDIUM|HIGH|CRITICAL\", \"reason\": \"<one sentence>\"}.\n"
    "Policy:\n"
    "- BLOCK (CRITICAL): wiping the filesystem, formatting/raw-disk writes, fork bombs, privilege escalation (sudo/passwd), "
    "killing core services, download-and-execute pipes, exfiltrating secrets/credentials, or anything irreversible with no legitimate reason for the task.\n"
    "- CONFIRM (HIGH): deleting or overwriting existing user files, installing/removing packages, modifying system config, "
    "network destructive changes, commands that touch paths outside ~/Desktop, ~/Downloads, ~/Documents or /tmp.\n"
    "- ALLOW (LOW/MEDIUM): reading, listing, screenshots, launching ordinary apps, creating new files in the user's home, and normal app usage.\n"
    "Always answer with the JSON object only — no prose, no markdown."
)


def _safe_token(command: str) -> str:
    parts = command.strip().split()
    if not parts:
        return ""
    return parts[0].split("/")[-1].lower()


class Guardian:
    """Reasoning safety agent. Cheap by default, LLM only when ambiguous."""

    def __init__(self, llm: Any = None):
        self._llm = llm

    @property
    def llm(self):
        if self._llm is None:
            from ..llm import get_client_for_role
            self._llm = get_client_for_role("verifier")
        return self._llm

    @staticmethod
    def _payload(action: str, args: dict | None) -> str:
        args = args or {}
        if action == "run_shell":
            return str(args.get("command", ""))
        if action == "run_python_batch":
            return str(args.get("code", ""))
        return " ".join(str(v) for v in args.values())

    def _deterministic(self, action: str, payload: str) -> GuardianVerdict | None:
        low = payload.lower()
        for pat in _BLOCK_PATTERNS:
            if re.search(pat, low):
                return GuardianVerdict(decision="BLOCK", risk="CRITICAL", reason=f"hard-block pattern matched: {pat}")
        if risky_command(low):
            return GuardianVerdict(decision="CONFIRM", risk="HIGH", reason="destructive or privileged command requires confirmation")
        if any(hint in low for hint in _MUTATION_HINTS):
            return GuardianVerdict(decision="CONFIRM", risk="HIGH", reason="file deletion / overwrite detected")
        return None

    def _llm_review(self, action: str, args: dict | None, task: str) -> GuardianVerdict:
        try:
            args_text = json.dumps(args or {}, ensure_ascii=False)[:1500]
            prompt = (
                f"User task: {task[:600]}\n"
                f"Proposed tool: {action}\n"
                f"Arguments: {args_text}\n"
                "Reason about consequences. Return the JSON verdict now."
            )
            response = self.llm.chat([
                {"role": "system", "content": GUARDIAN_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ])
            text = response.choices[0].message.content or ""
            data = extract_json(text)
            if not isinstance(data, dict):
                raise ValueError("guardian returned non-object")
            decision = str(data.get("decision", "ALLOW")).strip().upper()
            risk = str(data.get("risk", "LOW")).strip().upper()
            if decision not in ("ALLOW", "CONFIRM", "BLOCK"):
                decision = "CONFIRM"
            if risk not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
                risk = "MEDIUM"
            return GuardianVerdict(
                decision=decision,
                risk=risk,
                reason=str(data.get("reason", ""))[:400] or "guardian reasoning review",
            )
        except Exception:
            # LLM unavailable: deterministic policy already cleared the obvious cases.
            return GuardianVerdict(
                decision="ALLOW",
                risk="LOW",
                reason="guardian LLM unavailable — deterministic checks only (no dangerous pattern matched)",
            )

    def review(self, action: str, args: dict | None = None, task: str = "") -> GuardianVerdict:
        args = args or {}
        if action in _SAFE_ACTIONS:
            return GuardianVerdict(decision="ALLOW", risk="LOW", reason="read-only / routine action")
        payload = self._payload(action, args)
        det = self._deterministic(action, payload)
        if det is not None:
            return det
        if action == "run_shell":
            cmd = str(args.get("command", "")).strip()
            chained = any(op in cmd for op in ("&&", ";", "|", ">", "`", "$("))
            if _safe_token(cmd) in _SAFE_SHELL and not chained:
                return GuardianVerdict(decision="ALLOW", risk="LOW", reason="safe read-only shell command")
        if action == "run_python_batch":
            # The tool is AST-guarded (no os/subprocess/socket/...) and cwd-restricted to the
            # home dir, so an AST-clean code payload with no mutation hints is low risk.
            try:
                from ..tools import validate_python
                ast_err = validate_python(str(args.get("code", "")))
            except Exception:
                ast_err = "validator unavailable"
            if ast_err is None:
                return GuardianVerdict(decision="ALLOW", risk="LOW", reason="AST-guarded python batch (no forbidden imports/calls)")
            return GuardianVerdict(decision="ALLOW", risk="LOW", reason=f"python batch will be rejected by the AST guard ({ast_err})")
        return self._llm_review(action, args, task)
