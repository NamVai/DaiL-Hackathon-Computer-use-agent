# Agent Build Instructions

Before any code change:
1. Read `AGENTS.md`, `PLAN.md`, and `PROGRESS.md`.
2. Inspect existing files and do not discard working checkpoints.
3. Keep `PLAN.md` as the source of truth for schemas, routes, WebSocket events, and tool contracts.
4. Implement one checkpoint at a time. After it passes verification, update `PROGRESS.md`, run `git add -A`, and commit `cpX: <title>`.
5. If blocked, record the exact command, the last ~40 lines of output, and the next debugging step in `PROGRESS.md`.

Core invariants:
- No hardcoded task scripts.
- Every mutation goes through the safety and STOP checks.
- Verifier tools are read-only.
- Keep local-LLM behavior provider-safe and role-aware.
