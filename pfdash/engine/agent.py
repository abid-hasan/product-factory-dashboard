"""Run one role on its planned model through the skill's own tools/worker.py, streaming its output to a log.

The command line comes from worker.build() and the answer from worker.parse(), so a skill update that
changes how a tool is called reaches the dashboard without a copy here. The only change: Claude runs
with stream-json so the dashboard can show commands and file edits while the agent works.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import config, events
from ..config import DASH_DIR, read_json, write_json


class QuotaExhausted(Exception):
    pass


class Stopped(Exception):
    pass


@dataclass
class Result:
    ok: bool
    answer: str = ""
    error: str = ""
    quota: bool = False
    seconds: float = 0
    tokens: int = 0
    model: str = ""
    files: list = field(default_factory=list)


_workers: dict[str, object] = {}
_agents_lock = threading.RLock()   # re-entrant: the SIGTERM handler may run while the main thread holds it
TEAM_NATIVE = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
AGENT_FOR_ROLE = {"pm": "pf-pm", "designer": "pf-designer", "architect": "pf-architect", "coder": "pf-coder",
                  "coder-light": "pf-coder-light", "reviewer": "pf-reviewer", "reviewer-deep": "pf-reviewer-deep",
                  "qa": "pf-qa", "release": "pf-release", "scout": "il-scout", "analyst": "il-analyst"}


def load_worker(skill_dir: Path):
    path = Path(skill_dir) / "tools" / "worker.py"
    key = str(path)
    if key not in _workers:
        spec = importlib.util.spec_from_file_location(f"pf_worker_{len(_workers)}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _workers[key] = mod
    return _workers[key]


def safe_key(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", key)


class Agents:
    """Runs roles for one project and keeps agents.json / events.jsonl current."""

    def __init__(self, root: Path, pf_skill: Path, il_skill: Path | None, user_lang: str, dry_run: bool = False):
        self.root = Path(root)
        self.pf = pf_skill
        self.il = il_skill
        self.lang = user_lang
        self.dry = dry_run
        self.d = self.root / DASH_DIR
        (self.d / "agents").mkdir(parents=True, exist_ok=True)
        (self.root / "docs/product/.briefs").mkdir(parents=True, exist_ok=True)
        self._procs: dict[str, subprocess.Popen] = {}
        self.stop_flag = threading.Event()

    # ------------------------------------------------------------ plan
    def plan(self) -> dict:
        return read_json(self.root / "docs/product/models.json", {}) or {}

    def overrides(self) -> dict:
        return read_json(self.d / "overrides.json", {}) or {}

    def model_for(self, role: str) -> str:
        plan = self.plan()
        if role in ("judge", "orchestrator"):
            return self.overrides().get("judge") or plan.get("orchestrator") or "claude-fable-5-2"
        return self.overrides().get(role) or (plan.get("roles", {}).get(role) or {}).get("model") or plan.get("orchestrator") or "claude-sonnet-5-5"

    def catalog(self) -> dict:
        return {m["id"]: m for m in json.loads((self.pf / "tools" / "catalog.json").read_text(encoding="utf-8"))["models"]}

    def fallback(self, role: str, failed_model: str) -> str | None:
        """The skill's rule: after a quota error run the role on the session tool (Claude here) for the rest of the run."""
        team = read_json(self.pf / "roles" / "team.json", {}) or {}
        if self.il:
            il_team = read_json(self.il / "roles" / "team.json", {}) or {}
            team.setdefault("agents", {}).update(il_team.get("agents", {}))
        agent = (team.get("agents") or {}).get(AGENT_FOR_ROLE.get(role, ""), {})
        native = (agent.get("claude") or {}).get("model", "sonnet")
        cand = TEAM_NATIVE.get(native, "claude-sonnet-5-5")
        if cand == failed_model:
            cand = "claude-opus-5-5" if failed_model != "claude-opus-5-5" else "claude-sonnet-5-5"
        avail = set((read_json(Path.home() / ".cache/model-plan/available.json", {}) or {}).get("models", []))
        return cand if (not avail or cand in avail) and cand != failed_model else None

    # ------------------------------------------------------------ bookkeeping
    def _set_agent(self, run_key: str, /, **data) -> None:
        with _agents_lock, config.file_lock(self.d / "agents.lock"):
            cur = read_json(self.d / "agents.json", {}) or {}
            entry = cur.get(run_key, {})
            entry.update(data)
            cur[run_key] = entry
            # keep the file small: the last 200 runs
            if len(cur) > 200:
                for k in sorted(cur, key=lambda k: cur[k].get("started", ""))[: len(cur) - 200]:
                    cur.pop(k, None)
            write_json(self.d / "agents.json", cur)

    def mark_interrupted(self) -> None:
        with _agents_lock:
            cur = read_json(self.d / "agents.json", {}) or {}
            for k, a in cur.items():
                if a.get("status") == "running":
                    a["status"] = "interrupted"
            write_json(self.d / "agents.json", cur)

    def kill_orphans(self) -> int:
        """Agents left running by an engine that died (terminal closed, power cut): end them."""
        n = 0
        cur = read_json(self.d / "agents.json", {}) or {}
        for k, a in cur.items():
            pid = a.get("pid")
            if a.get("status") in ("running", "interrupted") and pid and _is_our_agent(pid, a):
                try:
                    os.killpg(int(pid), signal.SIGTERM)
                    n += 1
                except (OSError, ValueError):
                    pass
            if a.get("status") == "running":
                a["status"] = "interrupted"
        write_json(self.d / "agents.json", cur)
        return n

    def terminate_all(self) -> None:
        self.stop_flag.set()
        for p in list(self._procs.values()):
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

    # ------------------------------------------------------------ run
    def role_file(self, role: str) -> Path:
        name = {"coder-light": "coder.md", "reviewer-deep": "reviewer.md"}.get(role, f"{role}.md")
        if role in ("scout", "analyst") and self.il:
            return self.il / "roles" / name
        if role == "judge":
            return Path(__file__).resolve().parent.parent / "prompts" / "orchestrator.md"
        return self.pf / "roles" / name

    def run(self, role: str, brief: str, key: str, task: str = "", title: str = "", timeout: int = 3600,
            model: str | None = None, fresh: bool = False) -> Result:
        """Run one role. Quota errors switch to the fallback model once; a second one raises QuotaExhausted."""
        if self.stop_flag.is_set():
            raise Stopped()
        model = model or self.model_for(role)
        res = self._run_once(role, brief, key, task, title, timeout, model, fresh)
        if res.quota:
            fb = self.fallback(role, model)
            msg = f"{role}: {model} hit its usage limit"
            if not fb:
                raise QuotaExhausted(msg)
            with config.file_lock(self.d / "overrides.lock"):
                ov = self.overrides()
                ov[role] = fb
                write_json(self.d / "overrides.json", ov)
            events.emit(self.root, "log", level="warn", text=f"{msg}; {role} runs on {fb} for the rest of the run",
                        bn=f"{role}: {model} এর লিমিট শেষ; বাকি রানে {role} চলবে {fb} এ")
            _decision(self.root, "build", f"{role} moved from {model} to {fb} for the rest of the run", "usage limit reached (worker exit code 3)")
            res = self._run_once(role, brief, key, task, title, timeout, fb, fresh)
            if res.quota:
                raise QuotaExhausted(f"{role}: {fb} also hit its usage limit")
        return res

    def _run_once(self, role, brief, key, task, title, timeout, model, fresh) -> Result:
        cat = self.catalog()
        m = cat.get(model)
        if not m:
            return Result(False, error=f"unknown model {model}")
        brief_path = self.root / "docs/product/.briefs" / f"{safe_key(key)}.md"
        config.write_text(brief_path, brief)
        n = 1 + sum(1 for _ in (self.d / "agents").glob(f"{safe_key(key)}*.log"))
        run_key = f"{key}#{n}"
        log_path = self.d / "agents" / f"{safe_key(run_key)}.log"
        started = events.now()
        self._set_agent(run_key, role=role, model=model, model_name=m["name"], company=m["company"], cli=m["cli"],
                        task=task, title=title, status="running", started=started, key=key, last="")
        events.emit(self.root, "agent_start", key=run_key, role=role, model=model, company=m["company"], task=task)
        t0 = time.time()
        if self.dry:
            from .dryrun import fake_answer
            time.sleep(float(os.environ.get("PFD_DRY_DELAY", "0.6")))
            answer = fake_answer(self.root, role, brief, key)
            log_path.write_text(f"# dry run: {role} on {model}\n" + json.dumps({"type": "result", "result": answer[:2000]}) + "\n", encoding="utf-8")
            res = Result(True, answer=answer, model=model, seconds=time.time() - t0)
        else:
            res = self._exec(m, role, brief, key, log_path, run_key, timeout, fresh)
            res.model = model
            res.seconds = time.time() - t0
        status = "done" if res.ok else ("quota" if res.quota else "failed")
        self._set_agent(run_key, status=status, seconds=round(res.seconds), tokens=res.tokens, ended=events.now(),
                        error=res.error[:300] if res.error else "")
        events.emit(self.root, "agent_end", key=run_key, role=role, model=model, company=m["company"], task=task,
                    ok=res.ok, seconds=round(res.seconds), tokens=res.tokens, error=(res.error or "")[:300])
        return res

    def _exec(self, m: dict, role: str, brief: str, key: str, log_path: Path, run_key: str, timeout: int, fresh: bool = False) -> Result:
        skill = self.il if role in ("scout", "analyst") and self.il else self.pf
        worker = load_worker(skill)
        role_text = self.role_file(role).read_text(encoding="utf-8")
        state_path = self.root / "docs/product/.workers.json"
        state = read_json(state_path, {}) or {}
        skey = f"{key}:{m['id']}"
        session = None if fresh else state.get(skey)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "answer.txt"
            cmd = worker.build(m, role_text, brief, session, out)
            if m["cli"] == "claude" and "json" in cmd:
                i = cmd.index("--output-format")
                cmd[i + 1] = "stream-json"
                cmd.insert(i + 2, "--verbose")
            err_path = log_path.with_suffix(".err")
            with open(log_path, "w", encoding="utf-8") as lf, open(err_path, "w", encoding="utf-8") as ef:
                lf.write(f"# {role} on {m['id']} ({m['cli']}), key {key}{' (continues ' + session + ')' if session else ''}\n")
                lf.flush()
                p = subprocess.Popen(cmd, cwd=self.root, stdout=lf, stderr=ef, stdin=subprocess.DEVNULL,
                                     start_new_session=True, text=True)
                self._procs[run_key] = p
                self._set_agent(run_key, pid=p.pid)
                t0 = time.time()
                last_seen = ""
                while True:
                    try:
                        p.wait(timeout=2)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    if time.time() - t0 > timeout:
                        os.killpg(p.pid, signal.SIGTERM)
                        p.wait()
                        self._procs.pop(run_key, None)
                        return Result(False, error=f"{m['id']} timed out after {timeout}s")
                    if self.stop_flag.is_set():
                        os.killpg(p.pid, signal.SIGTERM)
                        p.wait()
                        raise Stopped()
                    last = _last_action(log_path)
                    if last and last != last_seen:
                        last_seen = last
                        self._set_agent(run_key, last=last)
            self._procs.pop(run_key, None)
            stdout = log_path.read_text(encoding="utf-8", errors="replace").split("\n", 1)[-1]
            stderr = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
            tokens = _tokens(m["cli"], stdout)
            if m["cli"] == "claude":
                res_line = next((ln for ln in reversed(stdout.splitlines()) if '"type":"result"' in ln.replace(" ", "")), "")
                answer, sid, err = worker.parse("claude", res_line or stdout, out)
            else:
                answer, sid, err = worker.parse(m["cli"], stdout, out)
        if sid and not fresh:
            worker.remember(state_path, skey, sid)
        if err or p.returncode != 0 or not (answer or "").strip():
            msg = (err or stderr or stdout or "no answer").strip()[-600:]
            return Result(False, answer=answer or "", error=msg, quota=bool(worker.QUOTA.search(msg)), tokens=tokens)
        return Result(True, answer=answer.strip(), tokens=tokens)


def _is_our_agent(pid, rec: dict) -> bool:
    """After a reboot pids are reused: only end a process whose command is still the agent's tool."""
    try:
        out = subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5).stdout
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    words = [rec.get("cli") or "", "panel.py"] if rec.get("role") == "panel" else [rec.get("cli") or ""]
    return bool(out.strip()) and any(w and w in out for w in words)


def _last_action(log_path: Path) -> str:
    """The latest command or file the agent touched, for the live card."""
    try:
        with open(log_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 20000))
            tail = f.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    from ..project import _readable
    for ln in reversed(tail):
        for item in reversed(_readable(ln)):
            if item["kind"] in ("cmd", "file"):
                return ("$ " if item["kind"] == "cmd" else "✎ ") + item["text"][:160]
    return ""


def _tokens(cli: str, stdout: str) -> int:
    total = 0
    for ln in stdout.splitlines():
        if not ln.startswith("{"):
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if cli == "claude" and d.get("type") == "result":
            u = d.get("usage") or {}
            total = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        elif cli == "codex" and d.get("type") == "turn.completed":
            u = d.get("usage") or {}
            total += int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
        elif cli == "agy":
            st = d.get("stats") or d.get("usage") or {}
            if isinstance(st, dict):
                total += sum(int(v) for k, v in st.items() if "token" in k and isinstance(v, (int, float)))
    return total


def _decision(root: Path, phase: str, decision: str, why: str, reversible: str = "Yes") -> None:
    p = Path(root) / "docs/product/DECISIONS.md"
    if not p.exists():
        config.write_text(p, "# Decisions taken without the user\n\n| When | Phase | Decision | Why | Reversible? |\n|---|---|---|---|---|\n")
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"| {time.strftime('%Y-%m-%d %H:%M')} | {phase} | {decision} | {why} | {reversible} |\n")


def save_blocks(root: Path, answer: str, base: str = "") -> list[str]:
    """Agents return files as `=== <path> ===` sections; write each one inside the project.

    A path that already starts with `base` or `docs/` is taken from the project root; any other path
    is taken inside `base` (the folder the brief named).
    """
    root = Path(root).resolve()
    saved = []
    parts = re.split(r"^===\s*(.+?)\s*===\s*$", answer, flags=re.M)
    for i in range(1, len(parts) - 1, 2):
        rel = parts[i].strip().strip("`").lstrip("/")
        body = parts[i + 1].strip("\n")
        body = re.sub(r"^```[a-zA-Z]*\n(.*)\n```\s*$", r"\1", body, flags=re.S)
        if base and not rel.startswith(("docs/", base.rstrip("/") + "/", "release/")):
            rel = f"{base.rstrip('/')}/{rel}"
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            continue
        config.write_text(target, body + "\n")
        saved.append(target.relative_to(root).as_posix())
    return saved
