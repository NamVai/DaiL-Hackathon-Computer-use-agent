import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    checks = {
        "FastAPI:8000": port_open(8000),
        "noVNC:6080": port_open(6080),
        "VNC:5900": port_open(5900),
        "xdotool": shutil.which("xdotool") is not None,
        "scrot": shutil.which("scrot") is not None,
        "fixtures": (Path.home() / "Downloads").exists(),
    }
    if checks["FastAPI:8000"]:
        try:
            with urlopen("http://127.0.0.1:8000/api/health", timeout=2) as response:
                checks["FastAPI:8000"] = response.status == 200
        except Exception:
            checks["FastAPI:8000"] = False
    for name, passed in checks.items():
        print(f"{name}={'PASS' if passed else 'FAIL'}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
