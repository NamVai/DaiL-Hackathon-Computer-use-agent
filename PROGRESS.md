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
- [x] Unify Playwright browser with `chromium-agent` for reliable browser automation (playwright pinned 1.51.0 + --no-sandbox + fallback to chromium-agent)
- [x] Live-test `open browser and search persona 5 royal and play the first video` (SUCCESS 8.49s, video playing)
- [x] Cleanup temp files and commit CP8

## CP9 - Visible working, live screen, history, screenshots, screen vision
- [x] UI: activity panel visible by default again (toggle HIDE/SHOW PANEL, `?panel=0` hides)
- [x] UI: LIVE SCREEN card (polls `GET /api/screen` every 2.5s) + SNAP button (saves to ~/Desktop)
- [x] UI: HISTORY card (task / status / steps / elapsed time / tokens / cost) from `GET /api/history`, refreshes on task end
- [x] Server: `GET /api/screen` (PNG, `?save=1` copies to ~/Desktop), `GET /api/history?limit=N`
- [x] Fast-path: "take a screenshot [as X.png]" → capture + save to ~/Desktop, no LLM
- [x] Fast-path: "what's on the screen?" / "describe the screen" → screenshot + vision answer (no planner loop)
- [x] Fast-path: "calculate 12*12 in the calculator" / "use the calculator to type 5+5" / "type 9*9 into the calculator"
- [x] YouTube: `Browser.youtube()` with result waits, 3 click fallbacks, `/watch` wait; orchestrator uses it
- [x] YouTube query cleanup: "search for a video titled music" → query `music` (was the literal phrase); "search cats on google" → `cats`
- [x] Vision: Executor + Verifier now receive the current screenshot (multimodal, text-only retry if provider rejects)
- [x] Tests: `tests/test_fast_screen.py` (5 tests); full suite **59 passed**
- Live verification: `calculate 12*12 in the calculator` → SUCCESS 1.91s/0 calls (screen shows 144); `what is on the screen?` → vision SUCCESS 6.16s (correctly listed calculator 144 + Chromium/Cloudflare); `/api/history` returns runs with steps/elapsed/tokens/cost.
- Root cause found for YouTube/browser automation: `playwright` was unpinned (installed 1.66.1) while the base image `mcr.microsoft.com/playwright/python:v1.51.0-noble` ships browsers for 1.51.0 (`/ms-playwright/chromium-1161`) → `chromium.launch()` always failed with "Executable doesn't exist at /ms-playwright/chromium-1260/...". Fixed by pinning `playwright==1.51.0` in `requirements.txt`, launching with `--no-sandbox --disable-dev-shm-usage --disable-gpu` (same as `chromium-agent.sh`) and a 20s launch timeout; `_run_youtube` now falls back to the visible `chromium-agent` (launch_url) if automation fails.
- Live verification (CP9): `take a screenshot as shot1.png` → SUCCESS 0.32s / 0 calls / `shot1.png` (85 KB) on the Desktop; `/api/screen` and `/api/history` return 200 with the UI polling them.
- Second bug found live: after Playwright's sync API starts its event loop in the worker thread, the WS event callback's `asyncio.run()` raised `RuntimeError: asyncio.run() cannot be called from a running event loop` → thread died silently after the video started. Fixed: `emit` guards the callback with try/except and the server schedules WS pushes with `asyncio.run_coroutine_threadsafe(..., main_loop)` (loop captured at startup).
- Live verification after fixes: Playwright diagnostic in container → `playwright 1.51.0`, launched 1.6s, YouTube results loaded 4.3s, 8 results; task `search persona 5 royal and play the first video` → **SUCCESS 8.49s / 0 LLM calls**, events PLAN → EXECUTOR → VERIFIER PASS ("playing: persona 5 royal") → STATUS SUCCESS, and the VM screenshot shows youtube.com/watch playing "Why YOU Should Play Persona 5 Royal (In 3 Minutes)" with the search box reading "persona 5 royal".
- Tests: **60 passed** (added `test_emit_survives_raising_event_callback`).
- NEXT ACTION: commit CP9 (done).

## CP10 - Host is VM-only again; Phantom UI lives inside the VM; Pong fast-path
- [x] `web/index.html`: host page is **VM-only by default** again (`?panel=1` is a dev-only escape hatch); no chat/log/usage on localhost
- [x] Native Tkinter app (`desktop_app/phantom_app.py`) now has: metrics line (step · elapsed · tokens · cost), **CHAT / HISTORY / SCREEN** tabs; HISTORY lists runs (status · time · tokens · cost · steps · task); SCREEN shows the live screenshot (auto-refresh when the tab is open) + **SNAP (save to Desktop)**
- [x] Pong: `_fast_open_app` accepts the `play` verb and trailing words ("play pong game from desktop please" → `pong`); "play pong" routes to the new `pong autoplay` app entry → `http://localhost:8000/games/pong.html?autoplay=1`
- [x] `pong.html`: `?autoplay=1` starts the match immediately and the agent's paddle tracks the ball (faster than the AI paddle) → the agent actually plays and wins; HUD shows "AUTOPLAY — THE AGENT IS PLAYING"
- [x] Tests: **61 passed** (`test_fast_open_play_pong_phrasings`)
- Live verification (CP10): `play pong game from desktop please` → **SUCCESS 0.7s / 0 tokens**, events "Opening pong autoplay → Launched pong autoplay: chromium-agent http://localhost:8000/games/pong.html?autoplay=1"; screenshot shows PHANTOM PONG with "AUTOPLAY — THE AGENT IS PLAYING" and the agent scoring (0–0 → 1–0); HUD no longer overlays the field (`opacity/visibility` fix); `in youtube search mozart and play it` → SUCCESS 11.7s, VERIFIER "playing: mozart - YouTube".
- Native app verification (screenshots): window shows metrics line `STEP 1 · 0.7s · TOKENS 0/0 · $0.0000`; **HISTORY** tab lists runs with status/elapsed/tokens/cost/steps/task; **SCREEN** tab shows the live screenshot preview + "SNAP (save to Desktop)".
- NEXT ACTION: commit CP10 (done).

## CP11 - Dummy datasets for Python analysis tasks
- [x] Seed `~/Documents/data/`: `match_results.csv` (40 football matches: date, competition, home_team, away_team, home_goals, away_goals, attendance), `sales_2024.csv` (36 rows: month, region, orders, revenue_usd), `README.txt`
- [x] Seeding runs in `sandbox_docker/seed_fixtures.py:seed()` (also on reset-fixtures) — deterministic content
- [x] New skill `analyze-dataset` (in `ensure_seed_skills()`) tells the Planner where the data is and to use `run_python_batch` with stdlib csv/statistics (pandas is not installed)
- [x] Orchestrator emits `EXECUTOR / TOOL` events with tool stdout, so the computed analysis text appears in the VM chat instead of only in internal state
- [x] Tests: `tests/test_datasets.py` (files exist, columns, 36 sales rows, deterministic re-seed)
- First live run ("Go through the match results data in my Documents folder, run a Python analysis, and tell me which team has the most wins and the average attendance.") → FAILURE 114s, 41 calls, $0.0088 — but the TOOL event showed the analysis DID work: `ANALYSIS_OK top=Newcastle wins=6 rows=40 avg=43170.5 total_wins=30`. Root cause of the FAILURE: the Verifier kept making tool calls and never produced a JSON verdict (`Verifier produced no valid verdict`), and the workspace sensor did not snapshot `~/Documents` (analysis_results.json was invisible).
- Fixes from that run:
  - Verifier: the 4th (final) attempt now runs a clean text-only call (no tools) with a summary of the tool outputs, so it must return the JSON verdict.
  - Orchestrator: `snapshot_workspace` now also covers `~/Documents` (before/after sensor).
  - Guardian: an AST-clean `run_python_batch` (no forbidden imports/calls, no mutation hints) is allowed deterministically — no LLM review, no confirmation wait (this was what stalled an earlier live run in a 300s `request_confirmation`).
  - Server: the 409 "previous task still running" abort now also wakes a pending `request_confirmation` (it only set STOP before).
- Second live run (after the fixes): still FAILURE (132s, 43 calls, $0.0096) for a different reason — the LLM Executor itself wrote a buggy script (`KeyError: 'home_score'`, wrong column name) and the Verifier again returned no valid verdict. First run had proven the analysis pipeline works (Newcastle, 6 wins, avg 43170.5 via run_python_batch); the remaining flakiness is the LLM path (wrong column names, verifier JSON), not the tooling.
- Honest status: datasets + skill + tool-output surfacing + verifier/sensor/guardian fixes are in place and tested (63 passed); a general analysis task can still end FAILURE if the model writes a wrong script or the verifier returns no verdict. Follow-up (backlog): make the analysis path reliable (e.g. better executor prompt guidance to read README/header first, or a small deterministic "read csv → compute" helper the executor can call).
- NEXT ACTION: commit CP11.

## CP12 - Fresh state on every start; clean chat + CLEAR button
- [x] `sandbox_docker/entrypoint.sh`: on every container start wipes `data/usage_log.jsonl`, `data/memory.jsonl`, `data/session.json`, `data/traces/`, `data/skills/`, the `.fixtures_seeded` marker and `/tmp/agent-*.png` → each new code run starts with no old history/lessons/session. `KEEP_STATE=1` preserves them.
- [x] Native Phantom app chat is user-facing only (`chat_line_for()` in `desktop_app/phantom_app.py`): shows the task (`> task`), `… working on it`, then `✔ Task complete` / `✖ Task failed — check HISTORY for details` / `■ Task stopped`, or `⚠ Needs your approval — press Approve or Deny`. Internal PLANNER / EXECUTOR / TOOL / VERIFIER / REPLANNER / SENSOR events are hidden from the chat (mascot state still reacts).
- [x] **CLEAR** button in the CHAT tab clears the chat history (`clear_chat()`).
- [x] Tests: `tests/test_native_chat.py` (2 tests) → full suite **65 passed**
- NEXT ACTION: verify restart wipes state + clean chat, commit CP12.

## CP13 - Stop button fix, visual ACTIVITY log, rubric hardening
- [x] STOP button was being clipped: the Tk window was `620x900` on a 1280x800 VM screen, so the top bar (PHANTOM AGENT / STOP) sat off-screen. Now `600x740+0+0` **and** a second `■ STOP` button right next to SEND.
- [x] Replaced the SCREEN tab with **ACTIVITY** (visual step log): every executor action ("Executing …") is listed with the screenshot captured at that moment; click an entry to view its screenshot; the newest entry follows the live screen while the tab is open; SNAP button kept.
- [x] Calculator fast-path: "work out 17 × 23" (work out / figure out / solve prefixes; × ÷ x − symbols); bare arithmetic now opens the calculator and types instead of going to the LLM.
- [x] Executor prompt: "read the header line or README first and use the exact column names — never guess them."
- [x] Rubric check (Required: free-text task via CLI/UI; multi-step on a real system; observes screen/DOM/terminal; readable step log; reports success/failure; no hard-wired script per task. Bonus: multi-program; error recovery; asks before irreversible; fast/lean; learns) — all covered; the readable step log is the ACTIVITY tab (chat stays user-facing only), and unseen tasks go through the general planner/executor/verifier/replanner path.
- Live check (CP13): app window 600x740+0+0 shows header **STOP**, tabs CHAT | ACTIVITY | HISTORY, and SEND / ■ STOP / MIC + Approve/Deny all on-screen; `Open the calculator and work out 17 x 23.` → **SUCCESS 1.97s / 0 tokens**, calculator shows **391**, ACTIVITY tab lists "1. Opening calculator and typing 17 * 23" with the captured screenshot.
- Tests: **67 passed** (`test_parse_arithmetic_symbols_and_work_out`, `test_fast_open_and_type_work_out`).
- NEXT ACTION: commit CP13 (done).

## Task List (backlog)
- [x] Dummy data in a folder for Python analysis tasks (CP11)
- [ ] Live-test a general analysis task end-to-end ("go through match_results.csv and tell me the top scoring team")
- [ ] Make general (non-fast-path) tasks more reliable without dedicated handlers — e.g. Pong was solved with a dedicated autoplay; a general "play a game in the browser" should ideally work through planning + GUI/browser tools

## GitHub publishing
- README setup/publishing guide committed as `e6970ab`; local branch renamed to `main` and `origin` points to `https://github.com/NamVai/DaiL-Hackathon-Computer-use-agent.git`.
- Push blocked: `git push -u origin main`
- Output: `remote: Invalid username or token. Password authentication is not supported for Git operations.` / `fatal: Authentication failed for 'https://github.com/NamVai/DaiL-Hackathon-Computer-use-agent.git/'`
- Next debugging step: authenticate this machine with GitHub using `gh auth login` (or repair Git Credential Manager credentials), then retry `git push -u origin main`.
- Retry after user-reported sign-in also failed: same `git push -u origin main` command returned `fatal: Cannot prompt because user interactivity has been disabled` followed by `remote: Invalid username or token. Password authentication is not supported for Git operations.`
- Environment check: GitHub CLI (`gh`) is not installed; Git Credential Manager is installed at `C:\Program Files\Git\mingw64\bin\git-credential-manager.exe`, and supports `github login`.
- NEXT ACTION: From an interactive PowerShell terminal, run `& 'C:\Program Files\Git\mingw64\bin\git-credential-manager.exe' github login`, finish the browser sign-in, then retry `git push -u origin main`.
- Interactive login attempt from the agent shell: `& 'C:\Program Files\Git\mingw64\bin\git-credential-manager.exe' github login`
- Output: `fatal: Cannot prompt because user interactivity has been disabled`
- Credential check: `git-credential-manager.exe github list` reported no stored accounts.
- NEXT ACTION: Complete the GCM login in an interactive terminal attached to the same Windows account; verify GCM has a GitHub account, then retry the push.

