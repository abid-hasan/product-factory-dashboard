"""Read and update docs/product/STATE.md, the skill's own resume file, in place."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .config import file_lock, write_text

PHASES = ["intake", "research", "prd", "design-and-stack", "checkpoint", "skeleton", "build",
          "design-qa", "release", "report", "finished"]
HALF2 = {"skeleton", "build", "design-qa", "release", "report"}
LINE = re.compile(r"^- (?P<key>[A-Za-z][A-Za-z ]*?):\s?(?P<val>.*)$")
LOG = re.compile(r"^- (?P<t>\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s+(?P<text>.*)$")

TEMPLATE = """# State

- Phase: intake
- Approved for build: no
- Stack: -
- Time budget: none
- Repo: -
- Current task: -
- Stage: -
- Round: -
- Done: 0 · Blocked: 0 · Skipped: 0 · Todo: 0
- Consecutive blocked: 0
- Tasks since regression: 0
- Design QA done: no
- Last update: {now}

## Log (one line per phase or task)
"""


def path(root: Path) -> Path:
    return Path(root) / "docs/product/STATE.md"


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def read(root: Path) -> dict:
    p = path(root)
    out = {"fields": {}, "log": [], "exists": p.exists()}
    if not p.exists():
        return out
    in_log = False
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            in_log = "log" in line.lower()
            continue
        if in_log:
            m = LOG.match(line)
            if m:
                out["log"].append({"t": m.group("t"), "text": m.group("text")})
            continue
        m = LINE.match(line)
        if m:
            out["fields"][m.group("key").strip()] = m.group("val").strip()
    f = out["fields"]
    phase = (f.get("Phase") or "").split("|")[0].strip().lower()
    out["phase"] = phase if phase in PHASES else ("intake" if not phase else phase)
    out["approved"] = (f.get("Approved for build") or "").lower().startswith("yes")
    out["current_task"] = re.split(r"\s", f.get("Current task", "-").strip() or "-")[0]
    out["stage"] = (f.get("Stage") or "-").split("|")[0].strip()
    rnd = re.match(r"\d+", f.get("Round", "") or "")
    out["round"] = int(rnd.group()) if rnd else 0
    out["repo"] = f.get("Repo", "")
    out["last_update"] = f.get("Last update", "")
    return out


def lock(root: Path):
    return file_lock(Path(root) / "docs/product/.dashboard/state.lock")


def update(root: Path, log: str | None = None, **fields) -> None:
    """Set fields (keys as in STATE.md, underscores for spaces) and optionally append a log line."""
    p = path(root)
    with lock(root):
        text = p.read_text(encoding="utf-8") if p.exists() else TEMPLATE.format(now=stamp())
        lines = text.splitlines()
        fields = {k.replace("_", " "): v for k, v in fields.items()}
        fields["Last update"] = stamp()
        log_at = next((i for i, ln in enumerate(lines) if ln.startswith("## ") and "log" in ln.lower()), None)
        head_end = log_at if log_at is not None else len(lines)
        for key, val in fields.items():
            for i in range(head_end):
                m = LINE.match(lines[i])
                if m and m.group("key").strip().lower() == key.lower():
                    lines[i] = f"- {m.group('key').strip()}: {val}"
                    break
            else:
                # insert a missing field right after the last field line
                last = max((i for i in range(head_end) if LINE.match(lines[i])), default=1)
                lines.insert(last + 1, f"- {key}: {val}")
                head_end += 1
                if log_at is not None:
                    log_at += 1
        if log:
            if log_at is None:
                lines += ["", "## Log (one line per phase or task)"]
            while lines and lines[-1].strip() == "":
                lines.pop()
            lines.append(f"- {stamp()} {log}")
        write_text(p, "\n".join(lines) + "\n")


def ensure(root: Path) -> None:
    if not path(root).exists():
        write_text(path(root), TEMPLATE.format(now=stamp()))
