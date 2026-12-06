"""Paths, the project registry, settings and where the two skills live."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

HOME = Path.home()
CONFIG = Path(os.environ.get("PFD_CONFIG_DIR", HOME / ".config" / "product-factory-dashboard"))
REGISTRY = CONFIG / "registry.json"
SETTINGS = CONFIG / "settings.json"
PRESETS = CONFIG / "presets.json"
SERVER_LOG = CONFIG / "server.log"
BUILD_LOCK = CONFIG / "build.lock"
BUILD_QUEUE = CONFIG / "build-queue.json"
PREFERRED_PORT = 4317

# Files the dashboard keeps next to the skill's own files. Not committed (added to .gitignore).
DASH_DIR = Path("docs/product/.dashboard")


def write_json(path: Path, data) -> None:
    """Write atomically: a crash or power cut leaves the old file or the new one, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


@contextmanager
def file_lock(path: Path):
    """An exclusive lock between processes (server and engine both edit TASKS.md and friends)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:
            pass
        yield


# ---------------------------------------------------------------- registry

def project_id(path: Path) -> str:
    path = Path(path).resolve()
    slug = re.sub(r"[^a-z0-9]+", "-", path.name.lower()).strip("-") or "project"
    return f"{slug}-{hashlib.sha1(str(path).encode()).hexdigest()[:6]}"


def load_registry() -> dict:
    data = read_json(REGISTRY, {}) or {}
    data.setdefault("projects", {})
    data.setdefault("server", {})
    return data


def save_registry(data: dict) -> None:
    with file_lock(CONFIG / "registry.lock"):
        write_json(REGISTRY, data)


def register_project(path: Path) -> str:
    path = Path(path).resolve()
    pid = project_id(path)
    with file_lock(CONFIG / "registry.lock"):
        data = load_registry()
        entry = data["projects"].get(pid, {})
        entry.update(path=str(path), opened=time.strftime("%Y-%m-%d %H:%M"))
        entry.setdefault("added", entry["opened"])
        data["projects"][pid] = entry
        write_json(REGISTRY, data)
    return pid


def forget_project(pid: str) -> None:
    with file_lock(CONFIG / "registry.lock"):
        data = load_registry()
        data["projects"].pop(pid, None)
        write_json(REGISTRY, data)


def project_path(pid: str) -> Path | None:
    entry = load_registry()["projects"].get(pid)
    return Path(entry["path"]) if entry else None


# ---------------------------------------------------------------- settings

DEFAULT_SETTINGS = {
    "language": "bn",          # dashboard UI language: bn | en
    "tool": "claude",          # which tool's strongest model is the orchestrator
    "notify": True,
    "auto_continue": False,    # continue stopped runs when the computer starts (later)
    "pf_skill": "",            # override paths to the skills
    "il_skill": "",
}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update(read_json(SETTINGS, {}) or {})
    return s


def save_settings(values: dict) -> dict:
    s = load_settings()
    s.update({k: v for k, v in values.items() if k in DEFAULT_SETTINGS})
    write_json(SETTINGS, s)
    return s


# ---------------------------------------------------------------- skills

BUNDLED_SKILLS = Path(__file__).resolve().parent / "skills"


def _first_skill(name: str, override: str, env: str) -> Path | None:
    """The skills ship inside the dashboard (pfdash/skills/), so nothing else has to be installed.

    A skill developer can point the dashboard at a working copy instead, with the environment
    variable or the setting; anything else always uses the bundled copy.
    """
    for c in (os.environ.get(env, ""), override):
        if c and (Path(c).expanduser() / "SKILL.md").exists():
            return Path(c).expanduser().resolve()
    bundled = BUNDLED_SKILLS / name
    return bundled if (bundled / "SKILL.md").exists() else None


def pf_skill() -> Path | None:
    return _first_skill("product-factory", load_settings().get("pf_skill", ""), "PFD_PF_SKILL")


def il_skill() -> Path | None:
    return _first_skill("idea-lab", load_settings().get("il_skill", ""), "PFD_IL_SKILL")


def skill_source(path: Path | None) -> str:
    """bundled | custom | missing"""
    if not path:
        return "missing"
    return "bundled" if BUNDLED_SKILLS in Path(path).parents else "custom"


def skill_version(path: Path | None) -> str:
    if not path:
        return ""
    m = re.search(r"^\s*version:\s*([\w.\-]+)", (path / "SKILL.md").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""
