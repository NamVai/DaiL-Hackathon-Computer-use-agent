# Computer Use Agent - Locked Plan

## Runtime
One Ubuntu 24.04 container runs Xvfb `:99`, fluxbox, x11vnc, noVNC, FastAPI, and the orchestrator as `agent`.

## Pydantic Contracts

### PlanStep
- `id`: string
- `description`: string
- `verify_criteria`: string
- `tool_tier`: `shell | browser | gui`
- `status`: `PENDING | ACTIVE | PASS | FAIL | REPLANNED`

### SensorReport
- `exit_code`: integer | null
- `error_pattern`: boolean
- `stderr`: string
- `file_changed`: boolean
- `file_changes`: array of objects
- `screenshot_changed`: boolean
- `screenshot_diff_ratio`: float
- `flags`: array of `EXIT_NONZERO | ERROR_PATTERN | NO_SCREEN_CHANGE | NO_FILE_CHANGE | TIMEOUT`

### Verdict
- `verdict`: `PASS | FAIL | NEEDS_USER`
- `evidence`: string

### Event
Exact fields: `type`, `role`, `tag`, `step`, `replan_count`, `message`, `elapsed_s`, `prompt_tokens`, `completion_tokens`, `model`, `data`.

### AgentState
- `task`: string
- `plan`: array of PlanStep
- `current_step`: integer
- `replan_count`: integer
- `steps_used`: integer
- `handoffs`: integer
- `prompt_tokens`: integer
- `completion_tokens`: integer
- `best_snapshot`: string
- `lessons_this_run`: array of strings
- `status`: `RUNNING | SUCCESS | FAILURE | NEEDS_USER | STOPPED`
- `events`: array of Event

## HTTP Routes
- `GET /`
- `GET /api/health`
- `POST /api/task`
- `POST /api/stop`
- `POST /api/confirm`
- `POST /api/reset-fixtures`
- `POST /api/transcribe`

## WebSocket
`GET /ws` broadcasts and accepts JSON Event payloads with exactly the Event fields above.

## Sandbox Interface
`start()`, `stop()`, `run_shell(command, timeout=30)`, `take_screenshot()`, `gui_click(x, y)`, `gui_type(text)`, `gui_hotkey(keys)`, `gui_scroll(direction, amount)`.

## Tool Result
`{"ok": bool, "error_code": str|null, "summary": str, "output": str}`

## Checkpoints
CP0 complete after docs/contracts exist. CP1 Docker sandbox. CP2 config/LLM. CP3 tools/safety/sensors. CP4 agents/orchestrator/CLI. CP5 server/UI. CP6 tests. CP7 scripts/README.
