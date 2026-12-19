"""One bounded DeepSeek SOTA research pass -> RESEARCH_NOTES.md.

Uses the DeepSeek Responses API (web_search tool) to surface the top proven,
lightweight December-2026 techniques for a single-container Ubuntu 24.04 +
Playwright + X11 + DeepSeek-V4.1-Flash-1214 Computer Use Agent. If the key is
missing or the endpoint rejects the Responses API `web_search` tool, it logs
gracefully and writes the proven fallback list already adopted in the codebase.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import get_settings

PROMPT = (
    "Identify the top 5 proven, lightweight, December 2026 SOTA techniques for a "
    "single-container Ubuntu 24.04 + Playwright + X11 + DeepSeek-V4.1-Flash-1214 "
    "Computer Use Agent. Focus on: hybrid grounding, self-correction, "
    "PTC/code-actions, token efficiency/prefix caching, and prompt-injection safety. "
    "Exclude anything needing heavy dependencies, extra GPUs, or third-party "
    "unvetted skill downloads. Return concise findings with cited URLs."
)

FALLBACK_NOTES = """# RESEARCH_NOTES.md — DeepSeek SOTA (December 2026)

Status: written from the proven fallback list (Responses API `web_search` not
available in this environment — no API key or unsupported endpoint).

## Adopted (high-ROI, zero-bloat)
1. **Effort-tiered cascade + static-first prompt caching** — per-role
   `reasoning_effort` (low routine / high audit / max replan-judge) and vision
   `detail`, with system+tools+SKILL index first and dynamic state last.
2. **Zoomed click-verification** — crosshair-before / 320px-crop-after around
   every GUI click, attached to the SensorReport + Verifier.
3. **Action-reversibility gate + auto-rollback** — REVERSIBLE/COMPENSATABLE/
   IRREVERSIBLE tiers with automatic `~/.agent_undo` snapshots + `/api/rollback`.
4. **Hybrid grounding (ARIA snapshots + PTC)** — Playwright ARIA `[eN]` refs with
   monotonic `snapshot_id`, plus an AST-guarded `run_python_batch` code-action tool.
5. **CaMeL-lite untrusted-data quarantine** — zero-tools JSON extraction from
   untrusted PDFs/webpages to block prompt injection.
6. **bBoN wide scaling** (optional) — sequential isolated rollouts + max-effort
   Judge selecting the best verified Behavior Narrative.
7. **Self-evolving local SKILL.md + OTel GenAI JSONL traces** — progressive
   disclosure, strictly local, never executes downloaded skills.

## Skipped (bloat / risk)
- Multi-GPU inference, vLLM/tensor-parallel serving, external skill marketplaces,
  third-party unvetted "agent SDKs", heavyweight RLHF reward models.
"""


def main() -> int:
    settings = get_settings()
    key = settings.llm_api_key or ""
    if not key:
        print("INFO: no LLM_API_KEY configured; writing proven fallback list.")
        Path("RESEARCH_NOTES.md").write_text(FALLBACK_NOTES, encoding="utf-8")
        return 0

    try:
        from openai import OpenAI
        client = OpenAI(api_key=key, base_url="https://api.deepseek.com")
        response = client.responses.create(
            model="deepseek-flash",
            tools=[{"type": "web_search"}],
            input=PROMPT,
        )
        text = getattr(response, "output_text", None) or str(response)
    except Exception as exc:
        print(f"INFO: Responses API web_search unavailable ({exc}); writing fallback list.")
        Path("RESEARCH_NOTES.md").write_text(FALLBACK_NOTES, encoding="utf-8")
        return 0

    notes = (
        "# RESEARCH_NOTES.md — DeepSeek SOTA (December 2026)\n\n"
        "Status: written from a live DeepSeek Responses API `web_search` pass.\n\n"
        f"{text}\n"
    )
    Path("RESEARCH_NOTES.md").write_text(notes, encoding="utf-8")
    print("PASS: RESEARCH_NOTES.md written from live research.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())