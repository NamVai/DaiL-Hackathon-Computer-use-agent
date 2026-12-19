#!/bin/bash
set -euo pipefail

export HOME="${HOME:-/home/agent}"
export DISPLAY="${DISPLAY:-:99}"

Xvfb :99 -screen 0 1280x800x24 &
XVFB_PID=$!

for _ in $(seq 1 50); do
  xdpyinfo -display :99 >/dev/null 2>&1 && break
  sleep 0.1
done

fluxbox >/tmp/fluxbox.log 2>&1 &
x11vnc -display :99 -forever -shared -rfbport 5900 >/tmp/x11vnc.log 2>&1 &
websockify --web=/usr/share/novnc/ 6080 localhost:5900 >/tmp/novnc.log 2>&1 &

python3 /app/sandbox_docker/seed_fixtures.py

exec uvicorn src.server:app --host 0.0.0.0 --port 8000
