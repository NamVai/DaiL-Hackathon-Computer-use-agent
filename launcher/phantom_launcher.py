"""Sandbox-safe Windows launcher for the Phantom Agent.

Locates the repo beside the executable, verifies Docker, runs
`docker compose up -d`, polls `/api/health` until `novnc_ok` is true, then opens
the app in a clean frameless browser window (Edge -> Chrome -> default browser).

Never runs the agent unsandboxed on the host.
"""

import json
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen


def repo_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def docker_available() -> bool:
    return shutil.which("docker") is not None


def docker_running() -> bool:
    try:
        completed = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=20)
        return completed.returncode == 0
    except Exception:
        return False


def start_docker_desktop() -> None:
    candidates = [
        r"C:\Program Files\Docker\Docker\Docker Desktop.exe",
        r"C:\Program Files\Docker\Docker\resources\bin\docker.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            subprocess.Popen([path])
            return
    print("Docker Desktop not found. Please start Docker Desktop manually.")


def wait_for_app(url: str, timeout: float = 180.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urlopen(url + "/api/health", timeout=2) as response:
                body = json.loads(response.read().decode("utf-8"))
                if response.status == 200 and body.get("novnc_ok"):
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def open_window(url: str) -> None:
    import platform
    if platform.system() == "Darwin":
        for app in ("Microsoft Edge", "Google Chrome"):
            if Path(f"/Applications/{app}.app").exists():
                subprocess.Popen(["open", "-na", app, "--args", f"--app={url}"])
                return
        webbrowser.open(url)
        return
    for browser in ("msedge", "chrome", "chromium", "chromium-browser", "google-chrome"):
        exe = shutil.which(browser)
        if exe:
            subprocess.Popen([exe, f"--app={url}"])
            return
    # Known Windows install paths as a fallback.
    for path in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if Path(path).exists():
            subprocess.Popen([path, f"--app={url}"])
            return
    webbrowser.open(url)


def main() -> int:
    root = repo_dir()
    print(f"Repo: {root}")

    if not docker_available():
        print("ERROR: docker CLI not found on PATH. Install Docker Desktop first.")
        return 2

    if not docker_running():
        print("Docker daemon not reachable — attempting to start Docker Desktop...")
        start_docker_desktop()
        for _ in range(30):
            time.sleep(3)
            if docker_running():
                print("Docker is running.")
                break
        else:
            print("ERROR: Docker still not reachable. Please start Docker Desktop manually.")
            return 3

    print("Starting containers (docker compose up -d)...")
    completed = subprocess.run(
        ["docker", "compose", "up", "-d"],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        print("ERROR: docker compose up failed:")
        print(completed.stderr or completed.stdout)
        return 4

    url = "http://127.0.0.1:8000"
    print(f"Waiting for {url}/api/health (novnc_ok=true)...")
    if not wait_for_app(url):
        print("WARNING: desktop not ready within timeout; opening UI anyway.")
    print(f"Opening {url} ...")
    open_window("http://localhost:8000")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())