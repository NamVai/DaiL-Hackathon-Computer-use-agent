# Computer Use Agent

A runnable, OS-agnostic, multi-agent self-correcting computer-use agent. One container runs Xvfb, fluxbox, x11vnc, noVNC, FastAPI, and the Python orchestrator.

## Ollama setup

```bash
ollama pull qwen3.5:9b
cp .env.example .env
docker compose up --build
```

The default `.env` uses one local model for every role:

```dotenv
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3.5:9b
```

LM Studio: set `LLM_BASE_URL=http://host.docker.internal:1234/v1`.  
vLLM: set `LLM_BASE_URL=http://host.docker.internal:8001/v1`.  
DeepSeek:

```dotenv
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=<deepseek-key>
LLM_MODEL=deepseek-flash
```

Optional role routing can override the base model:

```dotenv
PLANNER_MODEL=qwen3.5:9b
EXECUTOR_MODEL=qwen3.5:9b
VERIFIER_MODEL=qwen3.5:9b
REPLANNER_MODEL=qwen3.5:9b
```

Leave `LLM_MAX_TOKENS`, `LLM_REASONING_EFFORT`, and `LLM_NUM_CTX` empty unless explicitly needed.

## Build and run

```bash
docker compose up --build
python scripts/verify_all.py
python scripts/smoke_test_llm.py
python scripts/run_smoke_tasks.py
python -m pytest -v
```

Open `http://localhost:8000`.

## Checkpoints

Resume work by reading `AGENTS.md`, `PLAN.md`, and `PROGRESS.md` first. `PROGRESS.md` records completed checkpoints, verification output, decisions, and the exact next action.

## Known limits

- Windows/macOS/Linux host Docker must permit port publishing.
- Live LLM and desktop verification require the matching container or Ollama endpoint.
- Voice transcription is intentionally a 501 stub.
