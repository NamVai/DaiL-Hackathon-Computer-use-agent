#!/bin/bash
set -euo pipefail

export HOME="${HOME:-/home/agent}"
export DISPLAY="${DISPLAY:-:99}"

log() { echo "[entrypoint] $*" >&2; }

# --- Xvfb ----------------------------------------------------------------
# Clean any stale lock/socket left by a previous container run (docker
# compose restart reuses /tmp, so a leftover .X99-lock would block Xvfb).
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99 2>/dev/null || true

Xvfb :99 -screen 0 1280x800x24 -nolisten tcp &
XVFB_PID=$!

for _ in $(seq 1 50); do
  xdpyinfo -display :99 >/dev/null 2>&1 && break
  sleep 0.1
done

fluxbox >/tmp/fluxbox.log 2>&1 &

# --- Audio: PulseAudio null sink (sandboxed virtual device) ----------------
export XDG_RUNTIME_DIR=/tmp/runtime-agent
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR" 2>/dev/null || true
pulseaudio --start --exit-idle-time=-1 >/tmp/pulse.log 2>&1 || log "pulseaudio start failed"
sleep 0.6
pactl load-module module-null-sink sink_name=phantom_sink >/dev/null 2>&1 || true
pactl set-default-sink phantom_sink >/dev/null 2>&1 || true
pactl set-sink-mute phantom_sink 0 >/dev/null 2>&1 || true

# Seed the desktop (wallpaper, launcher icons, fluxbox menu) then start the
# desktop shell so the VM looks like a real computer, not a blank root window.
python3 /app/sandbox_docker/setup_desktop.py || log "desktop seed failed"
sleep 0.5
feh --bg-fill /home/agent/.phantom/wallpaper.png >/tmp/feh.log 2>&1 || true
pcmanfm --desktop >/tmp/pcmanfm.log 2>&1 &

# --- supervision loop: auto-restart a service if it dies ------------------
supervise() {
  local name="$1"; shift
  local logfile="$1"; shift
  (
    while true; do
      log "starting $name"
      "$@" >>"$logfile" 2>&1 || true
      log "$name exited; restarting in 1s"
      sleep 1
    done
  ) &
}

# x11vnc bound to loopback only; websockify exposes it on 0.0.0.0:6080.
supervise x11vnc /tmp/x11vnc.log \
  x11vnc -display :99 -forever -shared -nopw -rfbport 5900 -localhost

sleep 1
supervise websockify /tmp/novnc.log \
  websockify --web=/usr/share/novnc/ 0.0.0.0:6080 127.0.0.1:5900

# --- wait for TCP readiness ----------------------------------------------
wait_tcp() {
  local host="$1" port="$2" tries="${3:-60}"
  local i
  for i in $(seq 1 "$tries"); do
    if timeout 1 bash -c "</dev/tcp/$host/$port" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
  done
  return 1
}

log "waiting for VNC :5900"
wait_tcp 127.0.0.1 5900 || log "WARNING: VNC :5900 not ready"
log "waiting for noVNC :6080"
wait_tcp 127.0.0.1 6080 || log "WARNING: noVNC :6080 not ready"

# --- fresh runtime state on every container start --------------------------
# Wipe previous run history / lessons / session / traces so each new code run
# starts with no old information (set KEEP_STATE=1 to preserve them).
if [ "${KEEP_STATE:-0}" != "1" ]; then
  log "clearing previous runtime state (set KEEP_STATE=1 to keep)"
  rm -f /app/data/usage_log.jsonl /app/data/memory.jsonl /app/data/session.json
  rm -rf /app/data/traces /app/data/skills
  rm -f /home/agent/.fixtures_seeded
  rm -f /tmp/agent-*.png
fi

python3 /app/sandbox_docker/seed_fixtures.py

exec uvicorn src.server:app --host 0.0.0.0 --port 8000
