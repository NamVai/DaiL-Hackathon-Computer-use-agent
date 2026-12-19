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

## Checkpoints

Resume work by reading `AGENTS.md`, `PLAN.md`, and `PROGRESS.md` first. `PROGRESS.md` records completed checkpoints, verification output, decisions, and the exact next action.

## Known limits

- Requires Docker Desktop with port publishing (8000; 6080 is an optional debug fallback).
- Live LLM/desktop verification requires a reachable DeepSeek (or local model) endpoint and a valid `LLM_API_KEY`.
- Voice transcription is intentionally a 501 stub.
- `bBoN` (`2x`/`3x`) and the SOTA `research_sota.py` live pass require a working DeepSeek API key.

