"""The small event log every phase, task stage and agent writes to (docs/product/.dashboard/events.jsonl).

Each line is one JSON object with at least `t` (local time, ISO) and `type`. Lines are appended and
fsynced, so a power cut loses at most the line being written; a torn last line is skipped on read.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .config import DASH_DIR


def path(root: Path) -> Path:
    return Path(root) / DASH_DIR / "events.jsonl"


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def emit(root: Path, type_: str, **data) -> dict:
    ev = {"t": now(), "type": type_, **data}
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return ev


def read(root: Path, limit: int | None = None, types: set[str] | None = None) -> list[dict]:
    p = path(root)
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if types and ev.get("type") not in types:
                continue
            out.append(ev)
    return out[-limit:] if limit else out
