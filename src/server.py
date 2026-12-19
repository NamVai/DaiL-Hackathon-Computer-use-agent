import asyncio
import json
import socket
import tempfile
import threading
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from . import safety
from .bbon import BestOfN, default_judge
from .config import get_settings
from .metrics import log_run, read_log, tracker
from .orchestrator import Orchestrator
from .rollback import last_snapshot, rollback
from .skills import list_skills, load_skill
from .telemetry import list_traces, read_trace

try:
    from websockets.asyncio.client import connect as ws_connect  # websockets >= 14
except Exception:  # pragma: no cover - older websockets
    try:
        from websockets import connect as ws_connect  # type: ignore
    except Exception:  # pragma: no cover - websockets absent
        ws_connect = None  # type: ignore

app = FastAPI(title="Computer Use Agent")

_GAMES_DIR = Path(__file__).resolve().parents[1] / "web" / "games"
if _GAMES_DIR.exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/games", StaticFiles(directory=str(_GAMES_DIR)), name="games")

connections: set[WebSocket] = set()
worker: Orchestrator | None = None
worker_thread: threading.Thread | None = None
lock = threading.Lock()
current_state = None
current_run_id: str | None = None
main_loop: asyncio.AbstractEventLoop | None = None


@app.on_event("startup")
async def _capture_main_loop():
    """Remember the server's event loop so worker threads can push WS events safely."""
    global main_loop
    main_loop = asyncio.get_running_loop()


class TaskRequest(BaseModel):
    task: str
    parallel_n: int = 1


class ConfirmRequest(BaseModel):
    approved: bool


def _tcp_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


@app.get("/")
def index():
    return FileResponse(Path(__file__).resolve().parents[1] / "web" / "index.html")


@app.get("/api/health")
def health():
    settings = get_settings()
    vnc_ok = _tcp_open("127.0.0.1", 5900)
    novnc_ok = _tcp_open("127.0.0.1", 6080)
    in_container = Path("/.dockerenv").exists()
    return {
        "ok": True,
        "status": "ready",
        "desktop_ready": bool(vnc_ok and novnc_ok),
        "vnc_ok": vnc_ok,
        "novnc_ok": novnc_ok,
        "active_model": settings.llm_model,
        "provider_url_host": settings.provider_url_host,
        "ws_clients": len(connections),
        "in_container": in_container,
    }


@app.post("/api/task")
def start_task(request: TaskRequest):
    global worker, worker_thread, current_state, current_run_id
    if worker_thread and worker_thread.is_alive():
        safety.STOP.set()  # abort the slow/stale task so the next send can run
        safety.CONFIRM.set()  # also wake a pending confirmation wait (STOP alone doesn't)
        safety.CONFIRM_RESULT = False
        return JSONResponse(status_code=409, content={"ok": False, "error": "previous task still running — aborting it, press SEND again"})
    safety.STOP.clear()

    def callback(event):
        payload = event.model_dump()
        try:
            if main_loop is not None and main_loop.is_running():
                asyncio.run_coroutine_threadsafe(push_event(payload), main_loop)
            else:
                asyncio.run(push_event(payload))
        except Exception:
            pass

    def run():
        global current_state, current_run_id
        n = max(1, int(request.parallel_n or 1))
        result = BestOfN(n).run(
            request.task,
            lambda: Orchestrator(event_callback=callback).run(request.task),
            default_judge,
        )
        current_state = result["state"]
        current_run_id = getattr(current_state, "run_id", None)
        try:
            run_metrics = tracker.summary()["run"]
            log_run({
                "timestamp": time.time(),
                "task": request.task[:120],
                "status": current_state.status.value if current_state else "UNKNOWN",
                "steps": getattr(current_state, "steps_used", 0) if current_state else 0,
                "elapsed_s": round(run_metrics.get("elapsed_s", 0.0), 2),
                "model": get_settings().llm_model,
                "prompt_tokens": run_metrics["prompt_tokens"],
                "cached_tokens": run_metrics["cached_tokens"],
                "completion_tokens": run_metrics["completion_tokens"],
                "reasoning_tokens": run_metrics["reasoning_tokens"],
                "calls": run_metrics["calls"],
                "est_cost_usd": round(run_metrics["cost_usd"], 6),
                "est_cost_inr": round(run_metrics["cost_inr"], 6),
            })
        except Exception:
            pass
        try:
            from .session import session
            session.record(
                request.task,
                current_state.status.value if current_state else "UNKNOWN",
                getattr(current_state, "steps_used", 0) if current_state else 0,
                tracker.summary()["run"].get("elapsed_s", 0.0),
            )
        except Exception:
            pass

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


class MuteRequest(BaseModel):
    mute: bool | None = None


@app.post("/api/transcribe")
async def transcribe(request: Request):
    import os
    import shutil
    import subprocess
    import tempfile
    raw = await request.body()
    if not raw:
        return JSONResponse(status_code=400, content={"ok": False, "error": "no audio uploaded"})
    wav_bytes = raw
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            with tempfile.NamedTemporaryFile(suffix=".in", delete=False) as fin:
                fin.write(raw)
                in_path = fin.name
            out_path = in_path + ".wav"
            subprocess.run([ff, "-y", "-i", in_path, "-ar", "16000", "-ac", "1", out_path], capture_output=True, timeout=30)
            if os.path.exists(out_path):
                with open(out_path, "rb") as fh:
                    wav_bytes = fh.read()
        except Exception:
            pass
    settings = get_settings()
    base = os.environ.get("ASR_BASE_URL") or settings.llm_base_url
    key = os.environ.get("ASR_API_KEY") or settings.llm_api_key
    model = os.environ.get("ASR_MODEL") or "whisper-1"
    endpoint = os.environ.get("ASR_ENDPOINT") or (base.rstrip("/") + "/audio/transcriptions")
    if not key:
        return JSONResponse(status_code=400, content={"ok": False, "error": "ASR not configured (set ASR_API_KEY or LLM_API_KEY)"})
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {key}"},
                files={"file": ("audio.wav", wav_bytes, "audio/wav")},
                data={"model": model},
            )
        try:
            body = resp.json()
        except Exception:
            body = {}
        text = body.get("text") or body.get("transcript") or (body.get("data") or {}).get("text")
        if resp.status_code == 200 and text:
            return {"ok": True, "text": text}
        return JSONResponse(
            status_code=resp.status_code if resp.status_code >= 400 else 502,
            content={"ok": False, "error": str(body.get("error") or resp.text[:300])},
        )
    except Exception as exc:
        return JSONResponse(status_code=502, content={"ok": False, "error": f"ASR call failed: {exc}"})


@app.post("/api/audio/mute")
def audio_mute(req: MuteRequest):
    import shutil
    import subprocess
    if not shutil.which("pactl"):
        return JSONResponse(status_code=501, content={"ok": False, "error": "pactl not available (audio not configured)"})
    arg = "toggle" if req.mute is None else ("1" if req.mute else "0")
    try:
        r = subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", arg], capture_output=True, text=True, timeout=10)
        return {"ok": r.returncode == 0, "error": r.stderr or None}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/events")
def api_events():
    events = []
    if current_state is not None:
        try:
            events = [e.model_dump() for e in current_state.events]
        except Exception:
            events = []
    return {"ok": True, "events": events}


@app.get("/api/screen")
def api_screen(save: int = 0, name: str = ""):
    """Fresh screenshot of the VM desktop (PNG). ?save=1 also copies it to ~/Desktop."""
    try:
        from .sandbox.local_x11 import LocalX11Sandbox
        shot = LocalX11Sandbox().take_screenshot()
        if save:
            import shutil
            fname = Path(name).name if name else f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
            dest = Path.home() / "Desktop" / fname
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(shot, dest)
        data = Path(shot).read_bytes()
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})


@app.get("/api/history")
def api_history(limit: int = 30):
    """Completed runs (newest first) with status, steps, elapsed time, tokens and cost."""
    return {"ok": True, "runs": read_log(max(1, min(int(limit), 100)))}


@app.post("/api/rollback")
def api_rollback():
    global current_run_id
    if not current_run_id:
        return JSONResponse(status_code=404, content={"ok": False, "error": "no run to roll back"})
    step = last_snapshot(current_run_id)
    return rollback(current_run_id, step)


@app.get("/api/usage")
def api_usage():
    summary = tracker.summary()
    return {
        "ok": True,
        "run": summary["run"],
        "session": summary["session"],
        "recent": read_log(20),
    }


@app.get("/api/session")
def api_session():
    from .session import session
    return {"ok": True, **session.snapshot()}


@app.get("/api/traces")
def api_traces():
    return {"ok": True, "traces": list_traces()}


@app.get("/api/traces/{run_id}")
def api_trace(run_id: str):
    return {"ok": True, "run_id": run_id, "spans": read_trace(run_id)}


@app.get("/api/skills")
def api_skills():
    return {"ok": True, "skills": list_skills()}


@app.get("/api/skills/{slug}")
def api_skill(slug: str):
    content = load_skill(slug)
    if content is None:
        return JSONResponse(status_code=404, content={"ok": False, "error": "skill not found"})
    return {"ok": True, "slug": slug, "content": content}


@app.get("/api/screenshot/{name}")
def api_screenshot(name: str):
    # Only serve files from the sandbox temp dir, by basename (no traversal).
    base = Path(name).name
    if not base or base != name or "/" in name or "\\" in name:
        return JSONResponse(status_code=400, content={"ok": False, "error": "invalid screenshot name"})
    path = Path(tempfile.gettempdir()) / base
    if not path.exists():
        return JSONResponse(status_code=404, content={"ok": False, "error": "screenshot not found"})
    return FileResponse(str(path), media_type="image/png")


@app.get("/novnc/{path:path}")
async def novnc_proxy(path: str, request: Request):
    target = f"http://127.0.0.1:6080/{path}"
    if request.url.query:
        target += "?" + request.url.query
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(target)
    except Exception as exc:
        return JSONResponse(status_code=502, content={"error": f"noVNC backend unavailable: {exc}"})
    media_type = resp.headers.get("content-type", "application/octet-stream").split(";")[0]
    return Response(content=resp.content, media_type=media_type, status_code=resp.status_code)


@app.get("/novnc")
async def novnc_root():
    return Response(status_code=302, headers={"Location": "/novnc/vnc.html?autoconnect=true&resize=scale&path=websockify"})


async def _ws_tunnel(client: WebSocket, target_uri: str) -> None:
    if ws_connect is None:
        try:
            await client.close(code=1011)
        except Exception:
            pass
        return
    try:
        upstream = await ws_connect(target_uri)
    except Exception:
        try:
            await client.close()
        except Exception:
            pass
        return
    try:
        async def client_to_upstream():
            while True:
                msg = await client.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                data = msg.get("bytes") or msg.get("text")
                if data is not None:
                    await upstream.send(data)

        async def upstream_to_client():
            async for data in upstream:
                if isinstance(data, (bytes, bytearray, memoryview)):
                    await client.send_bytes(bytes(data))
                else:
                    await client.send_text(data)

        task_a = asyncio.create_task(client_to_upstream())
        task_b = asyncio.create_task(upstream_to_client())
        done, pending = await asyncio.wait({task_a, task_b}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    finally:
        try:
            await upstream.close()
        except Exception:
            pass


@app.websocket("/websockify")
async def ws_websockify(client: WebSocket):
    await client.accept()
    await _ws_tunnel(client, "ws://127.0.0.1:6080/websockify")


@app.websocket("/novnc/websockify")
async def ws_novnc_websockify(client: WebSocket):
    await client.accept()
    await _ws_tunnel(client, "ws://127.0.0.1:6080/websockify")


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
