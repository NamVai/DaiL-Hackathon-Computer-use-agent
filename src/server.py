import asyncio
import threading
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from .orchestrator import Orchestrator
from . import safety


app = FastAPI(title="Computer Use Agent")
connections: set[WebSocket] = set()
worker: Orchestrator | None = None
worker_thread: threading.Thread | None = None
lock = threading.Lock()
current_state = None


class TaskRequest(BaseModel):
    task: str


class ConfirmRequest(BaseModel):
    approved: bool


@app.get("/")
def index():
    return FileResponse(Path(__file__).resolve().parents[1] / "web" / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "status": "ready"}


@app.post("/api/task")
def start_task(request: TaskRequest):
    global worker, worker_thread, current_state
    if worker_thread and worker_thread.is_alive():
        return JSONResponse(status_code=409, content={"ok": False, "error": "task already running"})
    safety.STOP.clear()

    def callback(event):
        asyncio.run(push_event(event.model_dump()))

    def run():
        global current_state
        orchestrator = Orchestrator(event_callback=callback)
        current_state = orchestrator.run(request.task)

    worker_thread = threading.Thread(target=run, daemon=True)
    worker_thread.start()
    return {"ok": True, "status": "started"}


@app.post("/api/stop")
def stop():
    safety.STOP.set()
    safety.CONFIRM.set()
    safety.CONFIRM_RESULT = False
    return {"ok": True, "status": "stopping"}


@app.post("/api/confirm")
def confirm(request: ConfirmRequest):
    safety.CONFIRM_RESULT = request.approved
    safety.CONFIRM.set()
    return {"ok": True, "approved": request.approved}


@app.post("/api/reset-fixtures")
def reset_fixtures():
    from sandbox_docker.seed_fixtures import seed
    marker = Path.home() / ".fixtures_seeded"
    marker.unlink(missing_ok=True)
    seed()
    return {"ok": True, "status": "fixtures reset"}


@app.post("/api/transcribe")
def transcribe():
    return JSONResponse(status_code=501, content={"ok": False, "error": "Voice transcription is not implemented"})


async def push_event(payload: dict):
    stale = []
    for connection in list(connections):
        try:
            await connection.send_json(payload)
        except Exception:
            stale.append(connection)
    for connection in stale:
        connections.discard(connection)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connections.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.discard(websocket)
