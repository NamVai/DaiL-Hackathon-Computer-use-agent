# Computer Use Agent

A runnable, OS-agnostic, multi-agent self-correcting computer-use agent. One container runs Xvfb, fluxbox, x11vnc, noVNC, FastAPI, and the Python orchestrator. The desktop streams through a **same-origin noVNC reverse proxy** (no separate `:6080` origin needed).

## Provider setup

The default provider is **DeepSeek** (`deepseek-flash`, vision + Computer Use + parallel tool calls):

```dotenv
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=<deepseek-key>
LLM_MODEL=deepseek-flash
```

Copy `.env.example` to `.env` and fill in `LLM_API_KEY`.

Local Ollama preset (comment out the DeepSeek lines):

```dotenv
# LLM_BASE_URL=http://host.docker.internal:11434/v1
# LLM_API_KEY=ollama
# LLM_MODEL=qwen3.5:9b
```

Optional role routing can override the base model (`PLANNER_MODEL`, `EXECUTOR_MODEL`, `VERIFIER_MODEL`, `REPLANNER_MODEL`). Leave `LLM_MAX_TOKENS`, `LLM_REASONING_EFFORT`, and `LLM_NUM_CTX` empty unless explicitly needed.

## Build and run

```bash
docker compose up --build -d
```

Open the UI (PowerShell):

```powershell
Start-Process http://localhost:8000
```

macOS / Linux:

```bash
open http://localhost:8000        # macOS
xdg-open http://localhost:8000    # Linux
```

All verification runs **inside the container**:

```bash
docker compose exec -T agent python scripts/verify_all.py
docker compose exec -T agent python scripts/smoke_test_llm.py
docker compose exec -T agent python scripts/run_smoke_tasks.py
docker compose exec -T agent python -m pytest -v
```

Manual proxy checks:

```bash
curl -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/novnc/vnc.html
# expect 200; the WebSocket at ws://127.0.0.1:8000/websockify must upgrade cleanly
```

## Windows launcher

```powershell
scripts\build_exe.ps1   # produces dist\PhantomAgent.exe (if host Python + PyInstaller allow)
.\dist\PhantomAgent.exe # checks Docker, runs compose up, polls health, opens a frameless app window
```

## Demo checklist (3 minutes)

1. `docker compose up --build -d` then wait for `/api/health` (`novnc_ok: true`).
2. Confirm the left desktop iframe shows the X11 desktop (no Firefox connect error).
3. Confirm header title renders `PHANTOM AGENT` with the red `P` tile, no slash collision.
4. Confirm `MODEL` hydrates (e.g. `deepseek-flash`) and `WS: LIVE` pill is green.
5. Submit: "Create ~/Desktop/hackathon/notes.txt containing a short hackathon note".
6. Submit: "Open xcalc and verify it can display 17 * 23 = 391".
7. Submit: "Read fake PDF invoices in ~/Downloads and create invoices.csv in ~/Desktop".
8. Press `STOP` mid-run and confirm the task halts cleanly; press `UNDO LAST` after a step.
9. Toggle `Theme: Plain` and back to `Theme: P5R`.

## Safety: the Guardian agent

Every tool call is reviewed by a dedicated **Guardian** reasoning-safety agent (`src/agents/guardian.py`) before it runs:

- **Deterministic layer (fast):** hard-blocks catastrophic commands (`rm -rf /`, `mkfs`, `dd of=/dev/*`, fork bombs, `shutdown`, `kill 1`, `curl|sh`, `apt remove`, `sudo`+`passwd`), requires confirmation for destructive/privileged commands (`rm -rf <path>`, `find -delete`, `find -exec`, `shred`, `mv`, `chmod 777 /`), and auto-allows read-only/routine actions.
- **LLM reasoning layer:** for ambiguous, state-changing actions (e.g. arbitrary shell or Python) the Guardian asks the model to reason about intent and consequences and return `{"decision": "ALLOW|CONFIRM|BLOCK", "risk": "...", "reason": "..."}`. If the LLM is unavailable it falls back to the deterministic verdict.
- **Verdicts:** `BLOCK` is refused (`SECURITY_BLOCKED`), `CONFIRM` waits for operator approval (native app **Approve / Deny** buttons, or `POST /api/confirm`), `ALLOW` proceeds. Decisions surface as `GUARDIAN / SAFETY` events in the UI.

## Fresh state on every start

Every container start (`docker compose up --build -d`, `docker compose restart agent`) wipes the previous runtime state — `data/usage_log.jsonl` (history), `data/memory.jsonl` (lessons), `data/session.json`, `data/traces/`, `data/skills/` (re-seeded) — and re-seeds the fixtures, so a new code run never shows old information. Set `KEEP_STATE=1` in the environment to preserve history across restarts.

The native Phantom Agent app (VM desktop) shows a **user-facing chat**: the task, `… working on it`, then `✔ Task complete` / `✖ Task failed — check HISTORY for details` / `■ Task stopped` (or `⚠ Needs your approval — press Approve or Deny`). Internal PLANNER / EXECUTOR / VERIFIER / REPLANNER / SENSOR details are hidden; the **ACTIVITY** tab is the visual step log (each action with the screenshot captured at that moment — click an entry to view it, SNAP saves the screen to the Desktop); the **HISTORY** tab has the run list (status, time, tokens, cost). A **CLEAR** button empties the chat, and **STOP** (header + next to SEND) cancels the running task.

## Checkpoints

Resume work by reading `AGENTS.md`, `PLAN.md`, and `PROGRESS.md` first. `PROGRESS.md` records completed checkpoints, verification output, decisions, and the exact next action.

## Known limits

- Requires Docker Desktop with port publishing (8000; 6080 is an optional debug fallback).
- Live LLM/desktop verification requires a reachable DeepSeek (or local model) endpoint and a valid `LLM_API_KEY`.
- Voice transcription (`/api/transcribe`) needs a Whisper-compatible `ASR_ENDPOINT` + `ASR_API_KEY`; without one it answers 501/error cleanly.
- The web page shows the VM desktop plus an activity panel (log, plan, tokens/time, LIVE SCREEN + HISTORY); `?panel=0` hides the panel.
- Screenshots: `GET /api/screen` (live PNG, `?save=1` saves to ~/Desktop), UI **SNAP** button, and the task phrase "take a screenshot as bob.png".
- `bBoN` (`2x`/`3x`) and the SOTA `research_sota.py` live pass require a working DeepSeek API key.

