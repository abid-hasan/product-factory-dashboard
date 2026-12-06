"""The local web server: JSON API + static front end + a live change stream (SSE). 127.0.0.1 only."""
from __future__ import annotations

import argparse
import difflib
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, config, events, intake, launcher, models_api, project, state, tasks
from .config import DASH_DIR, read_json, write_json

STATIC = Path(__file__).resolve().parent / "static"
_doctor_cache = {"t": 0, "data": None}
_suggest_jobs: dict[str, dict] = {}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _root(pid: str) -> Path:
    p = config.project_path(pid)
    if not p:
        raise ApiError(404, "unknown project")
    return p


def doctor_cached(force: bool = False, wait: bool = True) -> dict | None:
    """The doctor runs a few slow commands, so the home page uses the last result and refreshes it in the background."""
    stale = force or not _doctor_cache["data"] or time.time() - _doctor_cache["t"] > 300
    if stale:
        if wait:
            _doctor_cache.update(t=time.time(), data=models_api.doctor())
        else:
            _start_doctor()
    return _doctor_cache["data"]


def _start_doctor():
    if _doctor_cache.get("running"):
        return
    _doctor_cache["running"] = True

    def run():
        try:
            _doctor_cache.update(t=time.time(), data=models_api.doctor())
        finally:
            _doctor_cache["running"] = False
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- handlers

def h_home(q, body):
    reg = config.load_registry()
    cards = []
    for pid, entry in reg["projects"].items():
        try:
            cards.append(project.card(pid, Path(entry["path"])))
        except Exception as e:  # one broken folder must not break the home page
            cards.append({"id": pid, "path": entry["path"], "name": Path(entry["path"]).name, "kind": "error",
                          "status": {"group": "stopped", "code": "error", "message": str(e)}})
    d = doctor_cached(wait=False)
    doc = {"ok": d["ok"], "tools": sum(1 for c in d["clis"].values() if c["installed"]), "models": len(d["models"]),
           "clis": {k: v["installed"] for k, v in d["clis"].items()}, "gh_user": d.get("gh_user", "")} if d else None
    return {"projects": cards, "doctor": doc, "settings": config.load_settings(),
            "version": __version__}


def h_project(pid, q, body):
    return project.overview(pid, _root(pid))


def h_docs(pid, q, body):
    root = _root(pid)
    return {"files": project.list_docs(root), "comments": project.comments(root)}


def h_doc(pid, q, body):
    root = _root(pid)
    rel = q.get("path", [""])[0]
    p = project.safe_path(root, rel)
    if not p or not p.is_file():
        raise ApiError(404, "no such file")
    text = p.read_text(encoding="utf-8", errors="replace")
    snap_dir = root / DASH_DIR / "seen"
    snap = snap_dir / (rel.replace("/", "__") + ".txt")
    changed = []
    if snap.exists():
        old = snap.read_text(encoding="utf-8", errors="replace").splitlines()
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, text.splitlines(), autojunk=False).get_opcodes():
            if tag in ("replace", "insert"):
                changed.append([j1, j2])
    seen_at = None
    seen = read_json(root / DASH_DIR / "seen.json", {}) or {}
    if rel in seen:
        seen_at = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(seen[rel]))
    return {"path": rel, "text": text, "changed": changed, "seen_at": seen_at,
            "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime)),
            "comments": [c for c in project.comments(root) if c.get("path") == rel]}


def h_doc_seen(pid, q, body):
    root = _root(pid)
    rel = body.get("path", "")
    p = project.safe_path(root, rel)
    if not p or not p.is_file():
        raise ApiError(404, "no such file")
    snap_dir = root / DASH_DIR / "seen"
    config.write_text(snap_dir / (rel.replace("/", "__") + ".txt"), p.read_text(encoding="utf-8", errors="replace"))
    with config.file_lock(root / DASH_DIR / "seen.lock"):
        seen = read_json(root / DASH_DIR / "seen.json", {}) or {}
        seen[rel] = p.stat().st_mtime
        write_json(root / DASH_DIR / "seen.json", seen)
    return {"ok": True}


ROLE_FOR_DOC = [("research/", "analyst"), ("PRD.md", "pm"), ("IDEA.md", "pm"), ("DESIGN.md", "designer"),
                ("design/", "designer"), ("STACK.md", "architect"), ("ARCHITECTURE.md", "architect"),
                ("TASKS.md", "architect"), ("RELEASE.md", "release"), ("release/", "release")]


def role_for(path: str) -> str:
    return next((r for k, r in ROLE_FOR_DOC if k in path), "orchestrator")


def h_comment(pid, q, body):
    root = _root(pid)
    with config.file_lock(root / DASH_DIR / "comments.lock"):
        items = read_json(root / DASH_DIR / "comments.json", []) or []
        if body.get("delete"):
            items = [c for c in items if c["id"] != body["delete"]]
        else:
            text = (body.get("text") or "").strip()
            if not text:
                raise ApiError(400, "empty comment")
            items.append({"id": f"c{int(time.time() * 1000)}", "path": body.get("path", ""), "quote": (body.get("quote") or "")[:400],
                          "text": text, "role": role_for(body.get("path", "")), "status": "open", "t": events.now()})
        write_json(root / DASH_DIR / "comments.json", items)
        _write_comments_md(root, items)
    events.emit(root, "comment", path=body.get("path", ""))
    return {"comments": items}


def _write_comments_md(root: Path, items: list[dict]) -> None:
    lines = ["# Comments from the user", "",
             "Written in the dashboard. Open comments go to the named role in its next brief.", ""]
    for c in items:
        lines.append(f"- [{c['status']}] {c['t'][:16].replace('T', ' ')} · `{c['path']}` · for {c['role']}: {c['text']}"
                     + (f" (on: \"{c['quote'][:120]}\")" if c.get("quote") else ""))
    config.write_text(root / "docs/product/COMMENTS.md", "\n".join(lines) + "\n")


def h_file(pid, q, body, handler):
    root = _root(pid)
    rel = q.get("path", [""])[0]
    p = project.safe_path(root, rel)
    if not p or not p.is_file():
        raise ApiError(404, "no such file")
    handler.send_file(p)
    return None


def h_tasks(pid, q, body):
    root = _root(pid)
    st = state.read(root)
    tl = tasks.parse(root)
    for t in tl:
        t.pop("raw", None)
        t.pop("fields", None)
    return {"tasks": tl, "current": st["current_task"], "stage": st["stage"], "round": st["round"],
            "counts": tasks.counts(tl), "running": project.engine_info(root).get("alive", False)}


def _git(root: Path, *args, timeout=20) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def h_task(pid, q, body):
    root = _root(pid)
    tid = q.get("id", [""])[0]
    t = tasks.get(root, tid)
    if not t:
        raise ApiError(404, "no such task")
    st = state.read(root)
    commit = None
    m = re.findall(r"\b([0-9a-f]{7,40})\b", t["notes"] or "")
    log = _git(root, "log", "--oneline", "-n", "5", "--grep", f"{tid} ")
    if log:
        commit = log.split()[0]
    elif m:
        commit = m[-1]
    diff = ""
    stat = ""
    if commit:
        stat = _git(root, "show", "--stat", "--format=%h %s%n%an · %ad", "--date=format:%Y-%m-%d %H:%M", commit)
        diff = _git(root, "show", "--format=", "--patch", commit, "--", ".", ":(exclude)docs/product")[:200_000]
    elif t["status"] == "in-progress":
        stat = _git(root, "diff", "--stat", "HEAD", "--", ".", ":(exclude)docs/product")
        diff = _git(root, "diff", "HEAD", "--", ".", ":(exclude)docs/product")[:200_000]
    qa_dir = root / "docs/product/qa" / tid
    shots = [p.relative_to(root).as_posix() for p in sorted(qa_dir.rglob("*.png"))] if qa_dir.is_dir() else []
    reports = []
    rep_dir = root / DASH_DIR / "reports"
    if rep_dir.is_dir():
        for p in sorted(rep_dir.glob(f"{tid}-*.md")):
            reports.append({"name": p.stem[len(tid) + 1:], "text": p.read_text(encoding="utf-8", errors="replace")[:30000]})
    rounds = [e for e in events.read(root, types={"task_stage", "task_done", "task_blocked"}) if e.get("task") == tid]
    return {"task": t, "commit": commit, "stat": stat, "diff": diff, "shots": shots, "reports": reports,
            "events": rounds, "current": st["current_task"] == tid, "stage": st["stage"] if st["current_task"] == tid else None}


def h_tasks_edit(pid, q, body):
    root = _root(pid)
    action = body.get("action")
    tid = body.get("id")
    t = tasks.get(root, tid)
    if not t:
        raise ApiError(404, "no such task")
    if t["status"] != "todo":
        raise ApiError(409, "only todo tasks can be moved or merged")
    ok = False
    if action == "move":
        ok = tasks.move(root, tid, body.get("before"))
    elif action == "promote":
        ok = tasks.promote(root, tid, body.get("to", "P0"))
    elif action == "merge":
        other = tasks.get(root, body.get("drop", ""))
        if not other or other["status"] != "todo":
            raise ApiError(409, "only todo tasks can be merged")
        ok = tasks.merge(root, tid, body["drop"])
    if not ok:
        raise ApiError(400, "could not change TASKS.md")
    events.emit(root, "log", text=f"User changed TASKS.md: {action} {tid}" + (f" + {body.get('drop')}" if action == "merge" else ""),
                bn=f"তুমি TASKS.md বদলেছ: {action} {tid}" + (f" + {body.get('drop')}" if action == "merge" else ""), level="user")
    return h_tasks(pid, q, body)


def h_research(pid, q, body):
    return project.features(_root(pid))


def h_research_choices(pid, q, body):
    root = _root(pid)
    choices = {k: v for k, v in (body.get("choices") or {}).items() if v in ("P0", "P1", "drop", "")}
    write_json(root / DASH_DIR / "feature_choices.json", choices)
    rows = project.features(root)["rows"]
    names = {r.get("Id", ""): r.get("Feature", "") for r in rows}
    lines = ["# The user's choices on the feature list", "",
             "Set in the dashboard. The PM follows these when writing or updating the PRD.", ""]
    for k in ("P0", "P1", "drop"):
        ids = [i for i, v in choices.items() if v == k]
        if ids:
            lines.append(f"- {k}: " + ", ".join(f"{i} {names.get(i, '')}".strip() for i in ids))
    config.write_text(root / "docs/product/research/USER-CHOICES.md", "\n".join(lines) + "\n")
    return {"choices": choices}


def h_mockups(pid, q, body):
    return project.mockups(_root(pid))


def h_mockup_review(pid, q, body):
    root = _root(pid)
    with config.file_lock(root / DASH_DIR / "mockups.lock"):
        data = read_json(root / DASH_DIR / "mockups.json", {}) or {}
        if body.get("choose_option") is not None:
            data["_chosen_option"] = body["choose_option"]
        else:
            data[body["path"]] = {"verdict": body.get("verdict"), "comment": body.get("comment", ""), "t": events.now()}
        write_json(root / DASH_DIR / "mockups.json", data)
    if body.get("verdict") == "change" and body.get("comment"):
        h_comment(pid, q, {"path": body["path"], "text": body["comment"]})
    return project.mockups(root)


def h_release(pid, q, body):
    return project.release(_root(pid))


def h_agents(pid, q, body):
    root = _root(pid)
    hist = events.read(root, limit=300, types={"agent_start", "agent_end"})
    return {"agents": project.running_agents(root), "log": project.log_lines(root, 200),
            "history": hist[::-1], "usage": project.usage(root), "engine": project.engine_info(root),
            "decisions": _read(root / "docs/product/DECISIONS.md")}


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def h_agent_log(pid, q, body):
    return {"lines": project.agent_log(_root(pid), q.get("key", [""])[0])}


def h_engine_log(pid, q, body):
    p = _root(pid) / DASH_DIR / "engine.log"
    return {"text": "\n".join(_read(p).splitlines()[-300:])}


# ---------------------------------------------------------------- models

def h_catalog(q, body):
    return {"catalog": models_api.catalog(), "available": models_api.available(),
            "roles": models_api.roles("product-factory"), "presets": models_api.presets(),
            "refresh": models_api.refresh_status(), "tool": models_api.default_tool(),
            "orchestrators": models_api.orchestrators()}


def h_draft(q, body):
    tool = body.get("tool") or models_api.default_tool()
    if body.get("preset"):
        plan = models_api.preset_plan(body["preset"], "product-factory", tool)
    else:
        plan = models_api.draft("product-factory", tool, body.get("fixed") or models_api.default_choices("product-factory", tool))
    return {"plan": plan, "warnings": models_api.check(plan)}


def h_check(q, body):
    """Check the plan exactly as the page has it (after a role or the orchestrator changed)."""
    plan = body.get("plan") or {}
    if body.get("tool"):
        plan = models_api.set_orchestrator(plan, body["tool"])
    else:
        plan = models_api.rerun_runs(plan)
    return {"plan": plan, "warnings": models_api.check(plan)}


def h_preset_save(q, body):
    plan = body["plan"]
    if body.get("as_default"):
        models_api.save_default("product-factory", plan.get("tool", "claude"), plan)
    if body.get("name"):
        models_api.save_preset(body["name"], plan)
    return {"presets": models_api.presets()}


def h_refresh(q, body):
    return {"started": models_api.start_refresh(), "refresh": models_api.refresh_status()}


def h_project_models(pid, q, body):
    root = _root(pid)
    plan = read_json(root / "docs/product/models.json", None)
    if body and body.get("plan"):
        new = models_api.rerun_runs(body["plan"])
        old = plan or {}
        models_api.write_plan(root, new)
        changed = [k for k, r in new["roles"].items() if (old.get("roles", {}).get(k, {}).get("model") != r["model"])]
        if old and old.get("orchestrator") != new.get("orchestrator"):
            events.emit(root, "log", level="user",
                        text=f"Orchestrator changed: {old.get('orchestrator')} → {new.get('orchestrator')} (from the next judgment call)",
                        bn=f"অর্কেস্ট্রেটর বদলেছে: {old.get('orchestrator')} → {new.get('orchestrator')} (পরের বিচারের কাজ থেকে)")
        if changed:
            events.emit(root, "log", level="user",
                        text="Model plan changed: " + ", ".join(f"{k} → {new['roles'][k]['model']}" for k in changed) + " (from the next task)",
                        bn="মডেল প্ল্যান বদলেছে: " + ", ".join(f"{k} → {new['roles'][k]['model']}" for k in changed) + " (পরের টাস্ক থেকে)")
        plan = new
    if not plan:
        tool = models_api.default_tool()
        plan = models_api.draft("product-factory", tool, models_api.default_choices("product-factory", tool))
        plan["_draft"] = True
    return {"plan": plan, "warnings": models_api.check(plan), "usage": project.usage(root)}


# ---------------------------------------------------------------- wizard and control

def h_suggest(q, body):
    idea = (body.get("idea") or "").strip()
    if not idea:
        raise ApiError(400, "empty idea")
    job = f"s{int(time.time() * 1000)}"
    _suggest_jobs[job] = {"done": False}

    def run():
        res = intake.suggest(idea, body.get("lang", "bn"))
        res["accounts"] = intake.detect_accounts()
        _suggest_jobs[job] = {"done": True, "result": res}
    threading.Thread(target=run, daemon=True).start()
    return {"job": job}


def h_suggest_poll(q, body):
    return _suggest_jobs.get(q.get("job", [""])[0], {"done": True, "result": None})


def h_intake(pid, q, body):
    """The wizard's answers: write them, then start the engine (which writes IDEA.md, LOCAL.md and the plan)."""
    root = _root(pid)
    kind = project.folder_kind(root)
    if kind == "project" and state.read(root)["phase"] not in ("intake",):
        raise ApiError(409, "this folder already has a project")
    if kind == "foreign" and not body.get("confirm_foreign"):
        raise ApiError(409, "folder has other files")
    data = {k: body.get(k) for k in ("idea", "name", "repo", "package", "pitch", "users", "platforms", "platform_reasons",
                                      "revenue", "languages", "data", "stack_wish", "time_budget", "must_have",
                                      "must_not", "competitors", "research_path", "dry_run") if body.get(k) is not None}
    data["created"] = events.now()
    data["user_lang"] = body.get("user_lang") or config.load_settings()["language"]
    write_json(root / DASH_DIR / "intake.json", data)
    if body.get("plan"):
        models_api.write_plan(root, models_api.rerun_runs(body["plan"]))
        if body.get("save_default"):
            models_api.save_default("product-factory", body["plan"].get("tool", "claude"), body["plan"])
    state.ensure(root)
    events.emit(root, "log", level="user", text="Wizard done; starting the run", bn="উইজার্ড শেষ, রান শুরু হচ্ছে")
    launcher.start_engine(root)
    return {"ok": True}


def h_intake_update(pid, q, body):
    """Edit a summary item from the dashboard; IDEA.md is rewritten, later phases pick it up."""
    root = _root(pid)
    it = project.intake(root)
    for k in ("platforms", "revenue", "languages", "stack_wish", "time_budget", "name", "data"):
        if k in body:
            it[k] = body[k]
    write_json(root / DASH_DIR / "intake.json", it)
    if it.get("idea"):
        acc = read_json(root / DASH_DIR / "accounts.json", None) or intake.detect_accounts()
        config.write_text(root / "docs/product/IDEA.md", intake.render_idea(it, acc))
    events.emit(root, "log", level="user", text=f"Summary edited: {', '.join(k for k in body)}",
                bn=f"সারাংশ বদলানো হলো: {', '.join(k for k in body)}")
    return project.overview(pid, root)


def h_control(pid, q, body):
    root = _root(pid)
    action = body.get("action")
    d = root / DASH_DIR
    ctl = read_json(d / "control.json", {}) or {}
    if action == "pause":
        project.stop_engine(root, now=False)
        events.emit(root, "log", level="user", text="Pause asked: stops after the current task", bn="Pause চাওয়া হলো: এখনকার টাস্ক শেষে থামবে")
    elif action == "stop":
        project.stop_engine(root, now=True)
        info = read_json(d / "engine.json", {}) or {}
        info.update(status="stopped", since=events.now(), updated=events.now())
        write_json(d / "engine.json", info)
        events.emit(root, "log", level="user", text="Stopped by the user", bn="তুমি Stop করেছ")
    elif action in ("start", "continue", "restart-task"):
        ctl.pop("pause", None)
        if action == "restart-task":
            ctl["restart_task"] = body.get("task") or state.read(root)["current_task"]
        write_json(d / "control.json", ctl)
        launcher.start_engine(root)
    elif action == "approve":
        st = state.read(root)
        if st["phase"] != "checkpoint":
            raise ApiError(409, "not at the checkpoint")
        state.update(root, Approved_for_build=f"yes ({state.stamp()})", Phase="skeleton",
                     log="user approved the build in the dashboard; skeleton next")
        events.emit(root, "log", level="user", text="Build approved", bn="Build অনুমোদন দিলে")
        ctl.pop("pause", None)
        write_json(d / "control.json", ctl)
        launcher.start_engine(root)
    elif action == "change":
        text = (body.get("text") or "").strip()
        if not text:
            raise ApiError(400, "say what to change")
        write_json(d / "change_request.json", {"text": text, "t": events.now()})
        events.emit(root, "log", level="user", text=f"Change asked at the checkpoint: {text}", bn=f"চেকপয়েন্টে বদল চাওয়া হলো: {text}")
        launcher.start_engine(root)
    elif action == "research-ok":
        write_json(d / "research_feedback.json", {"text": body.get("text", ""), "t": events.now()})
        launcher.start_engine(root)
    elif action == "dismiss-error":
        info = read_json(d / "engine.json", {}) or {}
        info.update(status="stopped", message="")
        write_json(d / "engine.json", info)
    else:
        raise ApiError(400, "unknown action")
    return project.overview(pid, root)


def h_open(pid, q, body):
    """Open a project file in the user's default editor (macOS `open`)."""
    root = _root(pid)
    p = project.safe_path(root, body.get("path", ""))
    if not p or not p.exists():
        raise ApiError(404, "no such file")
    cmd = ["open", "-t", str(p)] if sys.platform == "darwin" else ["xdg-open", str(p)]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True}


def h_forget(pid, q, body):
    config.forget_project(pid)
    return {"ok": True}


def h_add(q, body):
    p = Path(os.path.expanduser(body.get("path", ""))).resolve()
    if not p.is_dir():
        if body.get("create"):
            p.mkdir(parents=True, exist_ok=True)
        else:
            raise ApiError(404, "no such folder")
    pid = config.register_project(p)
    return {"id": pid, "kind": project.folder_kind(p)}


def h_settings(q, body):
    if body:
        return config.save_settings(body)
    return config.load_settings()


def h_doctor(q, body):
    return doctor_cached(force=bool(body.get("force")) if body else False)


# ---------------------------------------------------------------- routing

ROUTES = {
    ("GET", "/api/home"): h_home,
    ("GET", "/api/settings"): h_settings,
    ("POST", "/api/settings"): h_settings,
    ("GET", "/api/doctor"): h_doctor,
    ("POST", "/api/doctor"): h_doctor,
    ("GET", "/api/models/catalog"): h_catalog,
    ("POST", "/api/models/draft"): h_draft,
    ("POST", "/api/models/presets"): h_preset_save,
    ("POST", "/api/models/check"): h_check,
    ("POST", "/api/models/refresh"): h_refresh,
    ("POST", "/api/suggest"): h_suggest,
    ("GET", "/api/suggest"): h_suggest_poll,
    ("POST", "/api/projects"): h_add,
}
P_ROUTES = {
    ("GET", ""): h_project,
    ("GET", "docs"): h_docs,
    ("GET", "doc"): h_doc,
    ("POST", "doc/seen"): h_doc_seen,
    ("POST", "comments"): h_comment,
    ("GET", "tasks"): h_tasks,
    ("GET", "task"): h_task,
    ("POST", "tasks"): h_tasks_edit,
    ("GET", "research"): h_research,
    ("POST", "research"): h_research_choices,
    ("GET", "mockups"): h_mockups,
    ("POST", "mockups"): h_mockup_review,
    ("GET", "release"): h_release,
    ("GET", "agents"): h_agents,
    ("GET", "agent-log"): h_agent_log,
    ("GET", "engine-log"): h_engine_log,
    ("GET", "models"): h_project_models,
    ("POST", "models"): h_project_models,
    ("POST", "intake"): h_intake,
    ("POST", "summary"): h_intake_update,
    ("POST", "control"): h_control,
    ("POST", "forget"): h_forget,
    ("POST", "open"): h_open,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "pfdash"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet: only errors go to the log
        pass

    # security: only our own origin, on the loopback address
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def send_json(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def send_file(self, p: Path, cache=False):
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.suffix in (".md", ".txt", ".log", ".json"):
            ctype = "text/plain; charset=utf-8"
        if p.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        data = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-cache")
        if p.suffix == ".html" and STATIC not in p.parents:
            # project mockups: shown in a sandboxed frame, never with access to the dashboard
            self.send_header("Content-Security-Policy", "sandbox allow-same-origin")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        if not self._host_ok():
            self.send_json({"error": "bad host"}, 403)
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path
        try:
            if path == "/api/ping":
                self.send_json({"app": "product-factory-dashboard", "version": __version__, "pid": os.getpid()})
                return
            if path == "/api/stream":
                self.stream(q.get("p", [""])[0])
                return
            if not path.startswith("/api/"):
                self.static(path)
                return
            body = {}
            if method == "POST":
                if self.headers.get("X-PFD") != "1":  # simple CSRF guard: other sites cannot set it
                    raise ApiError(403, "missing header")
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode() or "{}") if n else {}
            fn = ROUTES.get((method, path))
            if fn:
                self.send_json(fn(q, body))
                return
            m = re.match(r"^/api/p/([\w\-]+)/?(.*)$", path)
            if m:
                fn = P_ROUTES.get((method, m.group(2)))
                if fn is h_file or m.group(2) == "file":
                    h_file(m.group(1), q, body, self)
                    return
                if fn:
                    self.send_json(fn(m.group(1), q, body))
                    return
            raise ApiError(404, "not found")
        except ApiError as e:
            self.send_json({"error": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)
            except OSError:
                pass

    def static(self, path):
        if path in ("/", "/index.html") or not path.startswith("/static/"):
            p = STATIC / "index.html"
        else:
            p = (STATIC / path[len("/static/"):]).resolve()
            if STATIC not in p.parents or not p.is_file():
                raise ApiError(404, "not found")
        self.send_file(p, cache=("/vendor/" in path or "/fonts/" in path))

    def stream(self, pid):
        """Server-sent events: a 'change' message names what changed, the page fetches it again."""
        root = config.project_path(pid) if pid else None
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        def snap():
            s = {"registry": _mtime(config.REGISTRY)}
            if root:
                d = root / DASH_DIR
                for k, p in (("state", root / "docs/product/STATE.md"), ("tasks", root / "docs/product/TASKS.md"),
                             ("events", d / "events.jsonl"), ("agents", d / "agents.json"), ("engine", d / "engine.json"),
                             ("models", root / "docs/product/models.json"), ("comments", d / "comments.json")):
                    s[k] = _mtime(p)
                s["docs"] = _tree_mtime(root / "docs/product") + _mtime(root / "release/RELEASE.md")
            else:
                for _pid, e in config.load_registry()["projects"].items():
                    pr = Path(e["path"])
                    s[_pid] = _mtime(pr / "docs/product/STATE.md") + _mtime(pr / DASH_DIR / "engine.json") + _mtime(pr / "docs/product/TASKS.md")
            return s

        last = snap()
        last_ping = time.time()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                time.sleep(1.0)
                cur = snap()
                changed = [k for k in cur if cur[k] != last.get(k)]
                if changed:
                    last = cur
                    self.wfile.write(f"event: change\ndata: {json.dumps(changed)}\n\n".encode())
                    self.wfile.flush()
                elif time.time() - last_ping > 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = time.time()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _tree_mtime(base: Path) -> float:
    best = 0.0
    if not base.is_dir():
        return best
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "qa"]
        for f in filenames:
            if f.endswith(".md"):
                try:
                    best = max(best, os.stat(os.path.join(dirpath, f)).st_mtime)
                except OSError:
                    pass
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=config.PREFERRED_PORT)
    a = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    httpd.daemon_threads = True
    reg = config.load_registry()
    reg["server"] = {"port": a.port, "pid": os.getpid(), "started": events.now(), "version": __version__}
    config.save_registry(reg)
    _start_doctor()
    if models_api.first_run_check():
        print(f"{events.now()} first run: checking which models this computer can use", flush=True)
    print(f"{events.now()} serving on http://127.0.0.1:{a.port} (pid {os.getpid()})", flush=True)

    def bye(*_):
        threading.Thread(target=httpd.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, bye)
    try:
        httpd.serve_forever()
    finally:
        reg = config.load_registry()
        if reg.get("server", {}).get("pid") == os.getpid():
            reg["server"] = {}
            config.save_registry(reg)


if __name__ == "__main__":
    main()
