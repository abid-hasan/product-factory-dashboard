"""Start the dashboard server and project engines as their own background processes.

Both are started in a new session, so closing the terminal or the browser tab does not stop them.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import config, project
from .config import DASH_DIR


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # a just-stopped server leaves TIME_WAIT
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def free_port() -> int:
    if port_free(config.PREFERRED_PORT):
        return config.PREFERRED_PORT
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ping(port: int, timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=timeout) as r:
            data = json.loads(r.read().decode())
            return data if data.get("app") == "product-factory-dashboard" else None
    except (OSError, ValueError):
        return None


def running_server() -> dict | None:
    srv = config.load_registry().get("server", {})
    port = srv.get("port")
    if port and ping(port):
        return srv
    return None


def ensure_server() -> int:
    srv = running_server()
    if srv:
        return srv["port"]
    port = free_port()
    config.CONFIG.mkdir(parents=True, exist_ok=True)
    log = open(config.SERVER_LOG, "a", encoding="utf-8")
    subprocess.Popen([sys.executable, "-m", "pfdash.server", "--port", str(port)],
                     stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
                     cwd=str(config.HOME), env={**os.environ, "PYTHONUNBUFFERED": "1"})
    for _ in range(60):
        time.sleep(0.15)
        if ping(port, 0.5):
            return port
    raise SystemExit(f"The dashboard server did not start. See {config.SERVER_LOG}")


def stop_server() -> bool:
    srv = config.load_registry().get("server", {})
    pid = srv.get("pid")
    if pid and project.pid_alive(pid):
        try:
            os.kill(int(pid), 15)
            return True
        except OSError:
            return False
    return False


def start_engine(root: Path, *args: str) -> int:
    """Start (or continue) the pipeline for one project folder. Returns the engine pid."""
    root = Path(root).resolve()
    info = project.engine_info(root)
    if info.get("alive"):
        return int(info["pid"])
    d = root / DASH_DIR
    d.mkdir(parents=True, exist_ok=True)
    log = open(d / "engine.log", "a", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "pfdash.engine", str(root), *args],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
                         cwd=str(root), env={**os.environ, "PYTHONUNBUFFERED": "1"})
    # write a first engine.json so the UI shows "starting" before the engine itself does
    cur = config.read_json(d / "engine.json", {}) or {}
    cur.update(pid=p.pid, status="running", updated=time.strftime("%Y-%m-%dT%H:%M:%S"), message="")
    cur.pop("waiting_for", None)
    config.write_json(d / "engine.json", cur)
    return p.pid


def open_browser(url: str) -> None:
    if os.environ.get("PFD_NO_BROWSER"):
        return
    if sys.platform == "darwin" and Path("/Applications/Google Chrome.app").exists():
        subprocess.run(["open", "-a", "Google Chrome", url], check=False)
        return
    import webbrowser
    webbrowser.open(url)
