# RESEARCH_NOTES.md — DeepSeek SOTA (December 2026)

Status: written from the proven fallback list (Responses API `web_search` not
available in this environment — no API key or unsupported endpoint). Run
`docker compose exec -T agent python scripts/research_sota.py` once a
DeepSeek API key is configured to refresh with live citations.

## Adopted (high-ROI, zero-bloat)

1. **Effort-tiered cascade + static-first prompt caching**
   Per-role `reasoning_effort` (`low` routine Executor, `high` Planner/Verifier/
   Final Audit, `max` Replanner/Judge) and vision `detail` (`low` vs `original`),
   sent only to providers that accept it (never Ollama). Prompt ordering is
   static-first: system prompt + tools + SKILL.md index before dynamic
   timestamp/state/screenshot, preserving the DeepSeek prefix cache.

2. **Zoomed click-verification**
   Before every GUI click a crosshair frame is captured; after a configurable
   settle wait (default 1.2s) a 320x320 crop is captured around the click point
   and attached to the `SensorReport` + Verifier + a compact UI thumbnail drawer.

3. **Action-reversibility gate + auto-rollback**
   Actions are classified REVERSIBLE (run now), COMPENSATABLE (auto-backup
   touched files under `/home/agent/.agent_undo/<run_id>/<step>/` before running),
   or IRREVERSIBLE (hard pause + confirmation modal). `POST /api/rollback` and the
   `UNDO LAST` button restore the latest snapshot. Global `STOP` is checked before
   every LLM call, handoff, and tool execution.

4. **Hybrid grounding: ARIA snapshots + PTC batch**
   Playwright ARIA accessibility snapshots emit `[e1]` refs with a monotonically
   incrementing `snapshot_id`; stale refs are rejected cleanly. A deterministic
   `run_python_batch(code)` tool runs an AST safety validator restricted to
   `/home/agent` for fast PDF/CSV/file tasks (DeepSeek's PTC recommendation).

5. **CaMeL-lite untrusted-data quarantine**
   `extract_structured_untrusted(raw_text, schema)` calls `deepseek-flash` with
   ZERO tools attached so a malicious PDF/webpage cannot invoke shell/write tools.

6. **bBoN wide scaling (optional)**
   `parallel_n` (`1` default, `2`/`3` in UI/CLI `--parallel-n`) runs isolated
   workspace rollouts sequentially (so `:99` GUI actions never collide), then a
   `max`-effort Judge promotes the best verified Behavior Narrative.

7. **Self-evolving local SKILL.md + OTel GenAI JSONL traces**
   Strictly local, human-readable `data/skills/<slug>/SKILL.md` (progressive
   disclosure; never downloads/executes untrusted skills) plus structured
   `data/traces/<run_id>.jsonl` spans surfaced via `/api/traces` and `/api/skills`.

## Skipped (bloat / risk)

- Multi-GPU inference, tensor-parallel/vLLM serving, extra accelerators.
- Third-party unvetted agent SDKs or skill marketplaces (network downloads).
- Heavy RLHF reward models / extra training loops.
- Anything requiring privileged host access or breaking the single-container model.
