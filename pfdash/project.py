"""Everything the dashboard shows about one project, read from docs/product/ (the source of truth)."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import events, state, tasks
from .config import DASH_DIR, read_json

PLATFORMS = ["android", "ios", "macos", "windows", "linux", "web", "api", "cli"]
IL_STEPS = ["brief", "scouts", "features", "panel", "report"]
PF_STEPS = ["prd", "design-and-stack", "checkpoint", "skeleton", "build", "design-qa", "release", "report"]
DOC_ORDER = ["IDEA.md", "research/REPORT.md", "research/FEATURES.md", "research/REVIEW.md", "RESEARCH.md",
             "PRD.md", "DESIGN.md", "STACK.md", "ARCHITECTURE.md", "TASKS.md", "DECISIONS.md", "POLISH.md",
             "MODELS.md", "STATE.md", "REPORT.md", "COMMENTS.md"]


def dash(root: Path) -> Path:
    return Path(root) / DASH_DIR


def product_dir(root: Path) -> Path:
    return Path(root) / "docs/product"


# ---------------------------------------------------------------- folder

def folder_kind(root: Path) -> str:
    """empty → new-project wizard; project → has docs/product; foreign → other files are here."""
    root = Path(root)
    if (root / "docs/product").is_dir():
        return "project"
    if not root.exists():
        return "missing"
    others = [p for p in root.iterdir() if not p.name.startswith(".")]
    return "empty" if not others else "foreign"


# ---------------------------------------------------------------- engine process

def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    try:  # a reused pid after a reboot is not our engine
        out = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
        return "pfdash" in out or "product-factory-dashboard" in out
    except (OSError, subprocess.TimeoutExpired):
        return True


def engine_info(root: Path) -> dict:
    """status: idle | running | queued | waiting | paused | stopped | interrupted | finished | error."""
    info = read_json(dash(root) / "engine.json", {}) or {}
    st = info.get("status", "idle")
    alive = pid_alive(info.get("pid"))
    if st in ("running", "queued") and not alive:
        info["status"] = "interrupted"
        info.setdefault("since", info.get("updated"))
    info["alive"] = alive
    ctl = read_json(dash(root) / "control.json", {}) or {}
    info["pause_requested"] = bool(ctl.get("pause")) and alive
    return info


def stop_engine(root: Path, now: bool) -> bool:
    """now=False: finish the current task, then stop (Pause). now=True: kill it and its agents (Stop)."""
    from .config import write_json
    info = read_json(dash(root) / "engine.json", {}) or {}
    pid = info.get("pid")
    if not now:
        write_json(dash(root) / "control.json", {"pause": True, "t": events.now()})
        return pid_alive(pid)
    if pid_alive(pid):
        try:
            os.killpg(os.getpgid(int(pid)), signal.SIGTERM)
        except OSError:
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
    return True


# ---------------------------------------------------------------- idea / intake

def intake(root: Path) -> dict:
    return read_json(dash(root) / "intake.json", {}) or {}


def _idea_field(text: str, *keys: str) -> str:
    for k in keys:
        m = re.search(rf"^- {re.escape(k)}:\s*(.+)$", text, re.M)
        if m and not m.group(1).strip().startswith("<"):
            return m.group(1).strip()
    return ""


def summary(root: Path) -> dict:
    root = Path(root)
    it = intake(root)
    idea_p = product_dir(root) / "IDEA.md"
    idea = idea_p.read_text(encoding="utf-8") if idea_p.exists() else ""
    name = it.get("name") or _idea_field(idea, "Product name", "App name") or root.name
    plats = it.get("platforms")
    if not plats:
        line = _idea_field(idea, "Platforms").lower()
        plats = [p for p in PLATFORMS if re.search(rf"\b{p}\b", line)]
    money = it.get("revenue") or {}
    if not money and idea:
        m = _idea_field(idea, "Monetisation", "Monetization")
        money = {"text": m[:220]} if m else {}
    langs = it.get("languages") or []
    if not langs and idea:
        langs_line = _idea_field(idea, "Languages")
        langs = [x.strip() for x in re.split(r",", re.sub(r"\.\s.*$", "", langs_line)) if x.strip()][:10]
    st = state.read(root)
    stack = []
    if st["fields"].get("Stack") and not st["fields"]["Stack"].startswith("<") and st["fields"]["Stack"] != "-":
        stack = [st["fields"]["Stack"]]
    stack_md = product_dir(root) / "STACK.md"
    if not stack and stack_md.exists():
        for m in re.finditer(r"^###\s+(.+)$\n(?:.*\n){0,6}?- Language and framework:\s*(.+)$", stack_md.read_text(encoding="utf-8"), re.M):
            stack.append(f"{m.group(1).strip()}: {m.group(2).split('— why')[0].strip()}")
    arch = product_dir(root) / "ARCHITECTURE.md"
    if not stack and arch.exists():
        first = re.search(r"(Flutter[^\n]{0,80}|React[^\n]{0,60}|Django[^\n]{0,60})", arch.read_text(encoding="utf-8"))
        if first:
            stack = [first.group(1).strip(" .")]
    plan = read_json(product_dir(root) / "models.json", {}) or {}
    return {
        "name": name,
        "idea": it.get("idea") or _idea_text(idea),
        "platforms": plats,
        "revenue": money,
        "languages": langs,
        "data": it.get("data") or _idea_field(idea, "Data"),
        "stack": stack,
        "stack_wish": it.get("stack_wish", ""),
        "time_budget": it.get("time_budget") or _idea_field(idea, "Time budget"),
        "repo": st["repo"] if st["repo"] not in ("", "-") else _idea_field(idea, "GitHub repo", "GitHub owner"),
        "plan": plan,
    }


def _idea_text(idea: str) -> str:
    m = re.search(r"## In the user's words\s*\n+(.+?)(?:\n\n|\n##)", idea, re.S)
    return m.group(1).strip().lstrip("> ").strip() if m else ""


# ---------------------------------------------------------------- pipeline

def _exists(root: Path, rel: str) -> bool:
    p = product_dir(root) / rel
    return p.exists() and p.stat().st_size > 40


def research_steps(root: Path) -> dict:
    r = product_dir(root) / "research"
    notes = [p for p in (r / "notes").glob("*.md")] if (r / "notes").is_dir() else []
    summ = read_json(r / "panel" / "summary.json", None)
    n_models = len(summ.get("models_answered", [])) if isinstance(summ, dict) else 0
    return {
        "brief": (r / "BRIEF.md").exists(),
        "scouts": len(notes),
        "features": (r / "FEATURES.md").exists(),
        "panel": n_models if summ is not None else 0,
        "panel_done": summ is not None,
        "report": (r / "REPORT.md").exists(),
        "review_mode": (r / "given").exists(),
    }


def pipeline(root: Path, st: dict | None = None, task_counts: dict | None = None) -> dict:
    st = st or state.read(root)
    phase = st["phase"]
    pi = state.PHASES.index(phase) if phase in state.PHASES else 0
    rs = research_steps(root)
    legacy_research = (product_dir(root) / "RESEARCH.md").exists() and not rs["brief"]
    il = []
    for key in IL_STEPS:
        done = {
            "brief": rs["brief"], "scouts": rs["scouts"] >= 3 or (rs["review_mode"] and rs["features"]),
            "features": rs["features"], "panel": rs["panel_done"], "report": rs["report"],
        }[key]
        if pi > 1 and not done:
            status = "skipped" if legacy_research else "done"
        else:
            status = "done" if done else "todo"
        il.append({"key": key, "status": status})
    if phase == "research":
        cur = next((s for s in il if s["status"] == "todo"), None)
        if cur:
            cur["status"] = "current"
    il[1]["sub"] = f"{rs['scouts']}/3" if rs["scouts"] else ""
    il[3]["sub"] = f"{rs['panel']}" if rs["panel"] else ""
    pf = []
    for key in PF_STEPS:
        idx = state.PHASES.index(key)
        status = "done" if pi > idx else ("current" if pi == idx else "todo")
        if phase == "finished":
            status = "done"
        pf.append({"key": key, "status": status})
    if task_counts and task_counts["total"]:
        b = next(s for s in pf if s["key"] == "build")
        b["sub"] = f"{task_counts['done']}/{task_counts['total']}"
    if (st["fields"].get("Design QA done") or "").lower().startswith("yes") and pi >= state.PHASES.index("design-qa"):
        next(s for s in pf if s["key"] == "design-qa")["status"] = "done"
    return {"phase": phase, "idea_lab": il, "product_factory": pf}


# ---------------------------------------------------------------- activity

def _parse_t(s: str) -> float | None:
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except (ValueError, TypeError):
            continue
    return None


def log_lines(root: Path, limit: int = 60) -> list[dict]:
    evs = events.read(root, types={"log"})
    if evs:
        return [{"t": e["t"], "text": e.get("text", ""), "text_bn": e.get("bn", ""), "level": e.get("level", "info")}
                for e in evs[-limit:]][::-1]
    st = state.read(root)
    return [{"t": x["t"].replace(" ", "T") + ":00", "text": x["text"], "level": "info"} for x in st["log"][-limit:]][::-1]


def running_agents(root: Path) -> list[dict]:
    agents = read_json(dash(root) / "agents.json", {}) or {}
    eng = engine_info(root)
    out = []
    for key, a in agents.items():
        if a.get("status") == "running" and not eng["alive"]:
            a = {**a, "status": "interrupted"}
        out.append({"key": key, **a})
    out.sort(key=lambda a: (a.get("status") != "running", a.get("started", "")), reverse=False)
    return out


def usage(root: Path) -> dict:
    """Tokens and seconds per role and per company, from finished agent runs."""
    by_role: dict[str, dict] = {}
    by_company: dict[str, float] = {}
    for e in events.read(root, types={"agent_end"}):
        r = by_role.setdefault(e.get("role", "?"), {"tokens": 0, "seconds": 0, "runs": 0})
        r["tokens"] += int(e.get("tokens") or 0)
        r["seconds"] += float(e.get("seconds") or 0)
        r["runs"] += 1
        by_company[e.get("company", "?")] = by_company.get(e.get("company", "?"), 0) + float(e.get("seconds") or 0)
    return {"roles": by_role, "companies": by_company}


def eta(root: Path, st: dict, tlist: list[dict]) -> dict:
    """Average minutes per finished task, and when the rest should be done."""
    times = []
    for e in events.read(root, types={"task_done"}):
        if e.get("seconds"):
            times.append(float(e["seconds"]))
    if not times:  # runs started in a terminal: use the STATE.md log
        stamps = [_parse_t(x["t"]) for x in st["log"] if re.search(r"\bT\w+ done\b", x["text"])]
        stamps = [s for s in stamps if s]
        gaps = [b - a for a, b in zip(stamps, stamps[1:]) if 0 < b - a < 3 * 3600]
        times = gaps
    left = sum(1 for t in tlist if t["status"] in ("todo", "in-progress"))
    if not times or not left:
        return {"avg_min": round(sum(times) / len(times) / 60) if times else None, "finish": None, "left": left}
    avg = sum(times[-10:]) / len(times[-10:])
    return {"avg_min": round(avg / 60), "finish": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + avg * left)), "left": left}


# ---------------------------------------------------------------- status for home and header

def status(root: Path, st: dict | None = None, eng: dict | None = None) -> dict:
    """One line about where the project is and whether it needs the user."""
    root = Path(root)
    kind = folder_kind(root)
    if kind != "project":
        return {"group": "new", "code": kind}
    st = st or state.read(root)
    eng = eng or engine_info(root)
    phase = st["phase"]
    waiting = eng.get("waiting_for")
    if phase == "finished":
        return {"group": "done", "code": "finished"}
    if eng.get("status") == "waiting" or (phase == "checkpoint" and not st["approved"]):
        return {"group": "needs", "code": waiting or "checkpoint", "message": eng.get("message", "")}
    if eng.get("status") == "error":
        return {"group": "needs", "code": "error", "message": eng.get("message", "")}
    if eng.get("status") == "running":
        return {"group": "running", "code": "paused-soon" if eng.get("pause_requested") else "running"}
    if eng.get("status") == "queued":
        return {"group": "running", "code": "queued"}
    if eng.get("status") in ("interrupted", "paused", "stopped"):
        return {"group": "stopped", "code": eng["status"], "since": eng.get("since") or eng.get("updated")}
    # driven from a terminal session (the skill itself), not from this dashboard
    lu = _parse_t(st.get("last_update", ""))
    if lu and time.time() - lu < 45 * 60:
        return {"group": "running", "code": "terminal"}
    if not st["exists"]:
        return {"group": "new", "code": "intake"}
    return {"group": "stopped", "code": "stopped", "since": st.get("last_update")}


def card(pid: str, root: Path) -> dict:
    root = Path(root)
    kind = folder_kind(root)
    base = {"id": pid, "path": str(root), "kind": kind, "name": root.name}
    if kind != "project":
        base["status"] = {"group": "new", "code": kind}
        return base
    st = state.read(root)
    tl = tasks.parse(root)
    tc = tasks.counts(tl)
    eng = engine_info(root)
    summ = summary(root)
    base.update({
        "name": summ["name"],
        "phase": st["phase"],
        "stage": st["stage"],
        "current_task": st["current_task"],
        "round": st["round"],
        "counts": tc,
        "status": status(root, st, eng),
        "last_update": st.get("last_update"),
        "platforms": summ["platforms"],
        "stack": summ["stack"][:1],
        "pipeline": pipeline(root, st, tc),
        "engine": {k: eng.get(k) for k in ("status", "message", "waiting_for", "since", "updated")},
    })
    cur = next((t for t in tl if t["id"] == st["current_task"]), None)
    if cur:
        base["current_title"] = cur["title"]
    running = [a for a in running_agents(root) if a.get("status") == "running"]
    if running:
        base["agent"] = {k: running[0].get(k) for k in ("role", "model_name", "company")}
    base["eta"] = eta(root, st, tl)
    return base


def overview(pid: str, root: Path) -> dict:
    root = Path(root)
    c = card(pid, root)
    if c["kind"] != "project":
        return c
    st = state.read(root)
    tl = tasks.parse(root)
    c.update({
        "summary": summary(root),
        "state": st["fields"],
        "approved": st["approved"],
        "agents": running_agents(root),
        "log": log_lines(root, 40),
        "usage": usage(root),
        "next": [{"id": t["id"], "title": t["title"], "size": t["size"]} for t in tl if t["status"] == "todo"][:5],
        "checkpoint": read_json(dash(root) / "checkpoint.json", None),
        "engine": engine_info(root),
    })
    return c


# ---------------------------------------------------------------- documents

def list_docs(root: Path) -> list[dict]:
    root = Path(root)
    base = product_dir(root)
    seen = read_json(dash(root) / "seen.json", {}) or {}
    files = []
    if base.is_dir():
        for p in base.rglob("*.md"):
            rel = p.relative_to(base).as_posix()
            if any(part.startswith(".") for part in p.relative_to(base).parts) or rel.startswith(("qa/", "research/notes/", "research/panel/", "research/given/")):
                continue
            files.append(("docs/product/" + rel, p))
        for sub in ("research/notes", "research/panel"):
            for p in sorted((base / sub).glob("*.md")) if (base / sub).is_dir() else []:
                files.append(("docs/product/" + p.relative_to(base).as_posix(), p))
    for extra in ("release/RELEASE.md", "release/privacy-policy.md", "README.md", "AGENTS.md"):
        if (root / extra).exists():
            files.append((extra, root / extra))
    order = {f"docs/product/{n}": i for i, n in enumerate(DOC_ORDER)}
    out = []
    for rel, p in files:
        st_ = p.stat()
        out.append({
            "path": rel,
            "name": p.name,
            "dir": str(Path(rel).parent) if not rel.startswith("docs/product/") else str(Path(rel[len("docs/product/"):]).parent).replace(".", ""),
            "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st_.st_mtime)),
            "changed": rel in seen and seen[rel] < st_.st_mtime - 1,
            "new": rel not in seen,
        })
    out.sort(key=lambda d: (order.get(d["path"], 100 + (0 if d["path"].startswith("docs/") else 50)), d["path"]))
    return out


def safe_path(root: Path, rel: str) -> Path | None:
    """Resolve a path the browser asked for, only inside the project folder."""
    root = Path(root).resolve()
    p = (root / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        return None
    return p


# ---------------------------------------------------------------- research

def _md_table(text: str, header_has: str) -> list[dict]:
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().startswith("|") and header_has.lower() in ln.lower() and i + 1 < len(lines) and re.match(r"^\s*\|[\s:\-|]+\|\s*$", lines[i + 1]):
            heads = [h.strip() for h in ln.strip().strip("|").split("|")]
            rows = []
            for row in lines[i + 2:]:
                if not row.strip().startswith("|"):
                    break
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                rows.append(dict(zip(heads, cells)))
            return rows
    return []


def features(root: Path) -> dict:
    r = product_dir(root) / "research"
    fx = r / "FEATURES.md"
    rows = _md_table(fx.read_text(encoding="utf-8"), "Feature") if fx.exists() else []
    summ = read_json(r / "panel" / "summary.json", None)
    feats = read_json(r / "panel" / "features.json", None)
    choices = read_json(dash(root) / "feature_choices.json", {}) or {}
    plans = _md_table(fx.read_text(encoding="utf-8"), "Plan") if fx.exists() else []
    votes = {}
    if isinstance(summ, dict):
        for f in summ.get("features", []):
            votes[f.get("id")] = f
    return {"rows": rows, "panel": summ, "features_json": feats, "choices": choices, "plans": plans,
            "votes": votes, "report": (r / "REPORT.md").exists(), "review": (r / "REVIEW.md").exists()}


# ---------------------------------------------------------------- mockups and screenshots

def mockups(root: Path) -> dict:
    base = product_dir(root) / "design" / "mockups"
    items = []
    if base.is_dir():
        for png in sorted(base.rglob("*.png")):
            rel = png.relative_to(Path(root)).as_posix()
            html = png.with_suffix(".html")
            option = png.parent.name if png.parent != base else ""
            w = h = 0
            try:
                with open(png, "rb") as f:
                    head = f.read(24)
                w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
            except OSError:
                pass
            items.append({"path": rel, "name": png.stem, "html": html.relative_to(Path(root)).as_posix() if html.exists() else None,
                          "dark": "dark" in png.stem.lower(), "w": w, "h": h, "option": option})
    reviews = read_json(dash(root) / "mockups.json", {}) or {}
    qa = []
    qd = product_dir(root) / "qa"
    if qd.is_dir():
        for p in sorted(qd.rglob("*.png"), key=lambda x: x.stat().st_mtime, reverse=True)[:120]:
            qa.append({"path": p.relative_to(Path(root)).as_posix(), "task": p.relative_to(qd).parts[0], "name": p.stem})
    icon = next((p for p in (product_dir(root) / "assets/icon.svg", product_dir(root) / "design/icon.svg") if p.exists()), None)
    return {"items": items, "reviews": reviews, "qa": qa,
            "options": sorted({i["option"] for i in items if i["option"]}),
            "icon": icon.relative_to(Path(root)).as_posix() if icon else None}


# ---------------------------------------------------------------- release

def release(root: Path) -> dict:
    root = Path(root)
    rel = root / "release"
    md = rel / "RELEASE.md"
    text = md.read_text(encoding="utf-8") if md.exists() else ""
    checks = []
    section = ""
    for ln in text.splitlines():
        if ln.startswith("## "):
            section = ln[3:].strip()
        m = re.match(r"^\s*- \[( |x|X)\]\s*(.+)$", ln)
        if m:
            checks.append({"section": section, "done": m.group(1).lower() == "x", "text": m.group(2)})
    you = []
    section = ""
    for ln in text.splitlines():
        if ln.startswith("## "):
            section = ln[3:].strip()
        m = re.match(r"^\s*- You:\s*(.+)$", ln)
        if m:
            you.append({"section": section, "text": m.group(1)})
    builds = []
    if (rel / "builds").is_dir():
        for p in sorted((rel / "builds").rglob("*")):
            if p.is_file():
                builds.append({"path": p.relative_to(root).as_posix(), "size": p.stat().st_size,
                               "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))})
    stores = sorted(p.name for p in (rel / "store").iterdir() if p.is_dir()) if (rel / "store").is_dir() else []
    shots = [p.relative_to(root).as_posix() for p in sorted((rel / "store").rglob("*.png"))][:60] if (rel / "store").is_dir() else []
    iap = _md_table(text, "Product id")
    return {"exists": md.exists(), "checks": checks, "you": you, "builds": builds, "stores": stores,
            "screenshots": shots, "iap": iap, "path": "release/RELEASE.md" if md.exists() else None}


# ---------------------------------------------------------------- comments

def comments(root: Path) -> list[dict]:
    return read_json(dash(root) / "comments.json", []) or []


def agent_log(root: Path, key: str, limit: int = 400) -> list[dict]:
    """A readable version of an agent's raw output stream: commands, file edits, messages."""
    p = dash(root) / "agents" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', key)}.log"
    if not p.exists():
        return []
    out = []
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines()[-4000:]:
        out.extend(_readable(raw))
    return out[-limit:]


def _short(s: str, n: int = 220) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _readable(line: str) -> list[dict]:
    line = line.strip()
    if not line:
        return []
    if line.startswith("#"):
        return [{"kind": "meta", "text": line.lstrip("# ")}]
    try:
        d = json.loads(line)
    except ValueError:
        return [{"kind": "text", "text": _short(line, 400)}]
    if not isinstance(d, dict):
        return []
    t = d.get("type")
    out = []
    # claude stream-json
    if t == "assistant":
        for c in (d.get("message") or {}).get("content", []):
            if c.get("type") == "text" and c.get("text", "").strip():
                out.append({"kind": "say", "text": _short(c["text"], 500)})
            elif c.get("type") == "tool_use":
                inp = c.get("input") or {}
                name = c.get("name", "")
                if name == "Bash":
                    out.append({"kind": "cmd", "text": _short(inp.get("command", ""))})
                elif name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    out.append({"kind": "file", "text": inp.get("file_path", "")})
                elif name in ("Read", "Glob", "Grep"):
                    out.append({"kind": "read", "text": _short(inp.get("file_path") or inp.get("pattern") or "", 160)})
                else:
                    out.append({"kind": "tool", "text": f"{name} {_short(json.dumps(inp, ensure_ascii=False), 140)}"})
    elif t == "result":
        out.append({"kind": "done", "text": _short(d.get("result", ""), 600)})
    # codex --json
    elif t in ("item.completed", "item.started"):
        it = d.get("item") or {}
        k = it.get("type") or it.get("item_type")
        if k == "command_execution" and t == "item.started":
            out.append({"kind": "cmd", "text": _short(it.get("command", ""))})
        elif k == "file_change" and t == "item.completed":
            for ch in it.get("changes", []):
                out.append({"kind": "file", "text": ch.get("path", "")})
        elif k in ("agent_message", "assistant_message") and t == "item.completed":
            out.append({"kind": "say", "text": _short(it.get("text", ""), 500)})
    elif t == "turn.completed":
        u = d.get("usage") or {}
        out.append({"kind": "meta", "text": f"tokens in {u.get('input_tokens', 0)} · out {u.get('output_tokens', 0)}"})
    # agy json (one object at the end)
    elif "response" in d and "status" in d:
        out.append({"kind": "done", "text": _short(d.get("response", ""), 600)})
    return out
