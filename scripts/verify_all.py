import json
import shutil
import socket
import sys
from pathlib import Path
from urllib.request import urlopen

REQUIRED_HEALTH_FIELDS = ("desktop_ready", "novnc_ok", "in_container")


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def in_container() -> bool:
    return Path("/.dockerenv").exists()


def main() -> int:
    if not in_container():
        print("FAIL: verify_all.py must run INSIDE the container (use `docker compose exec -T agent python scripts/verify_all.py`)")
        return 1

    checks = {
        "FastAPI:8000": port_open(8000),
        "noVNC:6080": port_open(6080),
        "VNC:5900": port_open(5900),
        "xdotool": shutil.which("xdotool") is not None,
        "scrot": shutil.which("scrot") is not None,
        "fixtures": (Path.home() / "Downloads").exists(),
    }
    try:
        with urlopen("http://127.0.0.1:8000/api/health", timeout=3) as response:
            body = json.loads(response.read().decode("utf-8"))
            checks["FastAPI:8000"] = response.status == 200
            for field in REQUIRED_HEALTH_FIELDS:
                checks[f"health.{field}"] = bool(body.get(field))
            checks["health.desktop_ready"] = bool(body.get("desktop_ready"))
            checks["health.novnc_ok"] = bool(body.get("novnc_ok"))
            checks["health.in_container"] = bool(body.get("in_container"))
    except Exception as exc:
        checks["FastAPI:8000"] = False
        print(f"FAIL: /api/health error: {exc}")
    for name, passed in checks.items():
        print(f"{name}={'PASS' if passed else 'FAIL'}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
