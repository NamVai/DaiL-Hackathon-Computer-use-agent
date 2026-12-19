# Progress

## CP0 - Repo Setup, Handoff Docs & Locked Contracts
- [x] Initial repository structure and checkpoint documents
- [x] .env example contains no real credentials
- [x] Contracts locked in PLAN.md
- Created/modified: AGENTS.md, .clinerules/workflow.md, .github/copilot-instructions.md, PLAN.md, PROGRESS.md, .env.example, .gitignore, requirements.txt, pytest.ini
- Verification: `git init` succeeded; all contract files exist; no secret values in `.env.example`
- NEXT ACTION: Implement CP1 Docker desktop sandbox files.

## CP1 - Docker Desktop Sandbox
- [x] Ubuntu container, X11 stack, noVNC, fixtures, and Compose wiring
- Created/modified: docker-compose.yml, sandbox_docker/Dockerfile, sandbox_docker/entrypoint.sh, sandbox_docker/seed_fixtures.py
- Verification: `python -m py_compile sandbox_docker/seed_fixtures.py`; Git Bash `bash -n sandbox_docker/entrypoint.sh`; `docker compose config` passed after creating a local `.env` from `.env.example`
- NEXT ACTION: Implement CP2 config, state, role-aware LLM client, and smoke test.

## CP2 - Config, Shared State, Role-Aware LLM & Smoke Test
- [x] Pydantic settings with empty optional values
- [x] Shared Pydantic state/event schemas
- [x] Provider-safe role-aware OpenAI-compatible client
- [x] OS-agnostic vision/tool-call smoke test
- Created/modified: src/__init__.py, src/config.py, src/state.py, src/llm.py, scripts/smoke_test_llm.py
- Verification: `python -m py_compile src/config.py src/state.py src/llm.py scripts/smoke_test_llm.py` passed.
- Live smoke test: blocked by unavailable local endpoint (`host.docker.internal:11434/v1`, request timed out). Recorded as an environment limitation, not a code failure.
- NEXT ACTION: Implement CP3 sandbox, browser, sensors, safety, and split toolsets.

## CP3 - Sandbox, Browser, Sensors, Safety & Split Toolsets
- [x] X11 sandbox and structured tool results
- [x] Visible Playwright browser
- [x] Deterministic workspace/screenshot sensors
- [x] STOP/confirmation and destructive command guards
- [x] Strictly read-only verifier tool definitions and implementations
- Created/modified: src/sandbox/base.py, src/sandbox/local_x11.py, src/browser.py, src/sensors.py, src/safety.py, src/tools.py
- Verification: `python -m py_compile src/sandbox/base.py src/sandbox/local_x11.py src/browser.py src/sensors.py src/safety.py src/tools.py` passed
- NEXT ACTION: Implement CP4 agent roles, memory, orchestrator, and CLI.

## CP4 - Agents, State Machine, Memory & CLI
- [x] Tolerant JSON parsing
- [x] Four role implementations
- [x] Bounded orchestrator with replan, verify, stall, and final audit hooks
- [x] Append-only lesson memory and CLI entry point
- Created/modified: src/agents/json_utils.py, src/agents/planner.py, src/agents/executor.py, src/agents/verifier.py, src/agents/replanner.py, src/memory.py, src/orchestrator.py, src/cli.py
- Verification: `python -m py_compile src/agents/json_utils.py src/agents/planner.py src/agents/executor.py src/agents/verifier.py src/agents/replanner.py src/memory.py src/orchestrator.py src/cli.py` passed
- NEXT ACTION: Implement CP5 FastAPI server and Persona 5-inspired split-screen UI.

## CP5 - FastAPI Server & Persona 5-Inspired UI
- [x] Required HTTP routes and transcribe 501 stub
- [x] Background task worker, STOP, confirmation, and WebSocket endpoint
- [x] Split 60/40 noVNC and Persona-style control UI
- [x] Theme toggle, reset fixtures, plan strip shell, counters, and approval banner
- Created/modified: src/server.py, web/index.html
- Verification: `python -m py_compile src/server.py`; local uvicorn returned `/api/health` 200, `/` 200, and `/api/transcribe` 501
- NEXT ACTION: Implement CP6 deterministic unit and integration tests.

## CP6 - Automated Test Suite
- [x] Pydantic/FastAPI/UI contract tests
- [x] Role fallback and optional environment tests
- [x] Screenshot, workspace, safety, and read-only shell tests
- [x] Happy-path and injected-failure recovery tests
- Created/modified: tests/test_contracts.py, tests/test_llm_hygiene.py, tests/test_sensors_and_safety.py, tests/test_orchestrator_recovery.py
- Verification: `python -m pytest -v` => **9 passed**
- NEXT ACTION: Implement CP7 operational scripts, README, and full final verification.

## CP7 - Operational Scripts, README & End-to-End Verification
- [x] Reset, verification, and smoke-task scripts
- [x] README setup, provider, Docker, test, and resume instructions
- [x] Final compile and test verification
- Created/modified: scripts/reset_fixtures.py, scripts/verify_all.py, scripts/run_smoke_tasks.py, README.md
- Verification: all project `.py` files compiled; `python -m pytest -v` => **9 passed**; `docker compose config` passed; TODO grep returned no matches; `.env.example` contained no real API key patterns
- Live environment blockers: no reachable Ollama endpoint during CP2 smoke test; full container/Desktop services require Docker and a local model endpoint
- NEXT ACTION: `READY_FOR_TEST`

NEXT ACTION: Initialize git and verify CP0 files.

## CP8 - Guardian Reasoning-Safety Agent (added by user request)
- [x] Dedicated reasoning safety agent `src/agents/guardian.py` (`Guardian` + `GuardianVerdict`)
- [x] Two-layer review: deterministic fast checks (hard-block patterns, risky-command heuristic, safe allowlist, chained-shell guard) then LLM reasoning review for ambiguous state-changing actions
- [x] Every tool call in `Executor._dispatch` now passes the Guardian gate (ALLOW / CONFIRM -> operator approval / BLOCK -> `SECURITY_BLOCKED`)
- [x] Orchestrator emits a `SAFETY` event whenever the Guardian blocks or asks for confirmation
- [x] Tests: `tests/test_guardian.py` (deterministic blocks/confirms, safe allowlist, LLM verdict parsing, fallback)
- Verification: `python -m pytest -q` inside rebuilt container => **54 passed**
- Live verification (task "delete the file fixture_1.png from my Desktop"):
  - The LLM Executor proposed `run_shell` with `rm -f -- /home/agent/Desktop/fixture_1.png ...`
  - The Guardian returned CONFIRM and emitted two `GUARDIAN/SAFETY` events (`{"tool":"run_shell","decision":"CONFIRM"}`)
  - The operator confirmation was denied (`POST /api/confirm {"approved": false}`); the task ended FAILURE
  - `/home/agent/Desktop/fixture_1.png` was still present afterwards (verified with `ls -la`)
- Also hardened: `find ... -delete`, `find ... -exec`, `shred`, `mv`, `wipefs` are treated as mutations (CONFIRM), never auto-allowed as "safe shell".
- Added higher-level reasoning guidance to the Planner/Verifier/Executor system prompts.
- NEXT ACTION: commit CP8.

## Task List (backlog)
- [x] Guardian reasoning-safety agent gating every tool call (CP8)
- [x] Live-verify Guardian: destructive task requires confirmation; file untouched (denied + ls -la)
- [x] Rebuild container image and re-run full pytest (54 passed)
- [x] Higher-level reasoning guidance in Planner/Verifier/Executor prompts
- [ ] Unify Playwright browser with `chromium-agent` for reliable browser automation
- [ ] Live-test `open browser and search persona 5 royal and play the first video`
- [ ] Cleanup temp files and commit CP8

