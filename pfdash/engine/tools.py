"""Deterministic helpers for the build: STACK.md commands, gates, git, the keep-awake process."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .. import config, events

# What the skill says must never be committed (build.md, step 6); added to .gitignore when seen.
IGNORE = ["build/", "dist/", "node_modules/", ".venv/", "venv/", "__pycache__/", ".env", "*.sqlite3", "*.db",
          "key.properties", "*.jks", "*.keystore", "docs/product/qa/", "docs/product/LOCAL.md",
          "docs/product/.briefs/", "docs/product/.workers.json", "docs/product/.dashboard/", "release/builds/",
          ".dart_tool/", ".gradle/", "Pods/", "DerivedData/", "*.apk", "*.aab", "*.ipa"]
FORBIDDEN = re.compile(r"(^|/)(node_modules|\.venv|venv|build|dist|\.dart_tool|DerivedData|Pods|__pycache__)/|"
                       r"(^|/)\.env$|\.(sqlite3|db|jks|keystore|apk|aab|ipa)$|key\.properties$|"
                       r"^docs/product/(qa/|LOCAL\.md|\.briefs/|\.workers\.json|\.dashboard/)|^release/builds/")


# ---------------------------------------------------------------- STACK.md

def components(root: Path) -> list[dict]:
    """Every component block in STACK.md with its platforms, folder and command table."""
    p = Path(root) / "docs/product/STACK.md"
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8")
    m = re.search(r"^## Components\s*$", text, re.M)
    body = text[m.end():] if m else text
    end = re.search(r"^## (?!#)", body, re.M)
    body = body[: end.start()] if end else body
    out = []
    for blk in re.split(r"^### ", body, flags=re.M)[1:]:
        name = blk.splitlines()[0].strip().strip("`").split()[0] if blk.strip() else ""
        name = re.sub(r"[^\w\-]", "", name) or "app"
        plats = re.search(r"^- Platforms:\s*(.+)$", blk, re.M)
        folder = re.search(r"^- Folder:\s*`?([^`\n]+?)`?\s*$", blk, re.M)
        cmds = []
        for row in re.findall(r"^\|(.+)\|\s*$", blk, re.M):
            cells = [c.strip() for c in row.split("|")]
            if len(cells) < 2 or cells[0].lower() in ("step", "") or set(cells[0]) <= set("-: "):
                continue
            cmd = cells[1]
            ticks = re.findall(r"`([^`]+)`", cmd)
            cmd = " && ".join(ticks) if ticks else cmd
            if not cmd or cmd in ("-", "n/a", "—"):
                continue
            notes = cells[2] if len(cells) > 2 else ""
            art = re.search(r"(?:artifact|output) path:\s*`?([^`|]+?)`?\s*$", notes)
            cmds.append({"step": cells[0], "cmd": cmd, "notes": notes, "artifact": art.group(1).strip() if art else ""})
        out.append({
            "name": name,
            "platforms": [x.strip().lower() for x in re.split(r"[,+/]", plats.group(1)) if x.strip()] if plats else [],
            "folder": (folder.group(1).strip() if folder else ".").split()[0],
            "commands": cmds,
        })
    return out


def step_cmds(comp: dict, *prefixes: str) -> list[dict]:
    return [c for c in comp["commands"] if c["step"].lower().startswith(prefixes)]


def debug_build(comp: dict, platform: str | None) -> dict | None:
    builds = step_cmds(comp, "debug build")
    if platform:
        for b in builds:
            if platform.lower() in b["step"].lower():
                return b
    return builds[0] if builds else None


def component_for(root: Path, name: str, platform: str = "") -> dict | None:
    """The STACK.md component a task names (`web (Next.js)`, `` `api` `` and the like match too)."""
    comps = components(root)
    if len(comps) == 1:
        return comps[0]
    key = re.sub(r"[`*]", "", name or "").strip().lower().split(" ")[0].split("(")[0].strip(" ,.:")
    hit = next((c for c in comps if c["name"].lower() == key), None) or \
        next((c for c in comps if key and (key in c["name"].lower() or c["name"].lower() in key)), None)
    if hit:
        return hit
    plat = re.split(r"[,\s]+", (platform or "").strip().lower())[0]
    return next((c for c in comps if plat and plat in c["platforms"]), None)


def run_cmd(root: Path, comp: dict | None, cmd: str, timeout: int = 1800, log: Path | None = None) -> tuple[bool, str]:
    """Run one STACK.md command non-interactively. Returns (ok, last part of the output)."""
    cwd = Path(root)
    if comp and comp.get("folder") not in (".", "", None) and not cmd.lstrip().startswith("cd "):
        cand = cwd / comp["folder"]
        if cand.is_dir():
            cwd = cand
    env = {**os.environ, "CI": "1", "TERM": "dumb"}
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, env=env)
        out = (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")
        ok = r.returncode == 0
    except subprocess.TimeoutExpired:
        out, ok = f"timed out after {timeout}s: {cmd}", False
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n$ {cmd}  (in {cwd})\n{out[-20000:]}\n[exit {'0' if ok else 'non-zero'}]\n")
    return ok, out[-6000:]


def gates(root: Path, comp: dict, with_build: bool, platform: str | None, log: Path) -> tuple[bool, str, str]:
    """Lint / analyze, type check, and optionally one debug build. Returns (ok, error text, artifact path)."""
    for c in step_cmds(comp, "lint", "analyze", "type"):
        ok, out = run_cmd(Path(root), comp, c["cmd"], log=log)
        if not ok:
            return False, f"Gate failed: {c['step']}\n$ {c['cmd']}\n{out}", ""
    art = ""
    if with_build:
        b = debug_build(comp, platform)
        if b:
            ok, out = run_cmd(Path(root), comp, b["cmd"], timeout=3600, log=log)
            if not ok:
                return False, f"Debug build failed: {b['step']}\n$ {b['cmd']}\n{out}", ""
            art = b.get("artifact", "")
    return True, "", art


def check_tools(root: Path) -> list[str]:
    """Run the version command of every tool STACK.md lists and record installed / missing there."""
    p = Path(root) / "docs/product/STACK.md"
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    missing = []
    in_tools = False
    for i, ln in enumerate(lines):
        if ln.startswith("## "):
            in_tools = "tools this computer needs" in ln.lower()
            continue
        if not in_tools or not ln.strip().startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() == "tool" or set(cells[0]) <= set("-: "):
            continue
        cmd = " ".join(re.findall(r"`([^`]+)`", cells[1])) or cells[1]
        if not cmd:
            continue
        try:
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            ok = r.returncode == 0
            ver = ((r.stdout or r.stderr).strip().splitlines() or [""])[0][:60]
        except subprocess.TimeoutExpired:
            ok, ver = False, ""
        cells[2] = f"installed {ver}".strip() if ok else "missing"
        if not ok:
            missing.append(cells[0])
        lines[i] = "| " + " | ".join(cells) + " |"
    config.write_text(p, "\n".join(lines) + "\n")
    return missing


# ---------------------------------------------------------------- git

def git(root: Path, *args: str, check: bool = False, timeout: int = 300) -> tuple[bool, str]:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return False, "git timed out"


def is_repo(root: Path) -> bool:
    return (Path(root) / ".git").exists()


def has_commit(root: Path) -> bool:
    return is_repo(root) and git(root, "rev-parse", "HEAD")[0]


def ensure_gitignore(root: Path) -> None:
    p = Path(root) / ".gitignore"
    cur = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    add = [x for x in IGNORE if x not in cur]
    if add:
        config.write_text(p, "\n".join(cur + ([""] if cur else []) + ["# Product Factory Dashboard: never committed"] + add) + "\n")


def guard_status(root: Path) -> list[str]:
    """Before every commit: anything that must not be committed gets a .gitignore line instead."""
    ok, out = git(root, "status", "--short", "--untracked-files=all")
    bad = []
    for ln in out.splitlines():
        path = ln[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ")[-1]
        if FORBIDDEN.search(path):
            bad.append(path)
    if bad:
        p = Path(root) / ".gitignore"
        cur = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        pats = set()
        for b in bad:
            m = re.search(r"(^|/)(node_modules|\.venv|venv|build|dist|\.dart_tool|DerivedData|Pods|__pycache__)/", b)
            pats.add(m.group(2) + "/" if m else b)
        config.write_text(p, "\n".join(cur + sorted(x for x in pats if x not in cur)) + "\n")
        git(root, "rm", "-r", "--cached", "--quiet", "--ignore-unmatch", *bad)
    return bad


def commit(root: Path, message: str) -> str | None:
    guard_status(root)
    git(root, "add", "-A")
    ok, out = git(root, "commit", "-m", message)
    if not ok and "nothing to commit" not in out:
        raise RuntimeError(f"git commit failed: {out[-400:]}")
    ok, h = git(root, "rev-parse", "--short", "HEAD")
    return h if ok else None


def push(root: Path) -> bool:
    ok, out = git(root, "remote")
    if not out.strip():
        return False
    ok, _ = git(root, "push", "-u", "origin", "HEAD", timeout=600)
    return ok


def stash(root: Path, label: str) -> bool:
    if not is_repo(root):
        return False
    ok, out = git(root, "status", "--porcelain", "--", ".", ":(exclude)docs/product")
    if not out.strip():
        return False
    ok, _ = git(root, "stash", "push", "-u", "-m", label, "--", ".", ":(exclude)docs/product")
    return ok


def find_task_commit(root: Path, task_id: str) -> str | None:
    if not has_commit(root):
        return None
    ok, out = git(root, "log", "--oneline", "-n", "1", "--grep", f"{task_id} ")
    return out.split()[0] if ok and out.strip() else None


def gh_user() -> str:
    if not shutil.which("gh"):
        return ""
    try:
        r = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        return r.stdout.strip() if r.returncode == 0 else ""
    except subprocess.TimeoutExpired:
        return ""


def repo_exists(full: str) -> bool:
    if not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "repo", "view", full], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    return r.returncode == 0


def create_repo(root: Path, full: str) -> tuple[bool, str]:
    r = subprocess.run(["gh", "repo", "create", full, "--private", "--source", ".", "--push"], cwd=root,
                       capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


# ---------------------------------------------------------------- keep awake

def keep_awake() -> subprocess.Popen | None:
    """macOS: caffeinate tied to this engine's pid, so it ends by itself if the engine dies."""
    if sys.platform != "darwin" or not shutil.which("caffeinate"):
        return None
    return subprocess.Popen(["caffeinate", "-dims", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def platforms_buildable_here(platforms: list[str]) -> list[str]:
    here = {"darwin": {"android", "ios", "macos", "web", "api", "cli"},
            "linux": {"android", "linux", "web", "api", "cli"}}.get(sys.platform, {"android", "windows", "web", "api", "cli"})
    return [p for p in platforms if p in here]


def now_ts() -> float:
    return time.time()
