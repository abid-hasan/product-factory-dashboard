"""The pipeline (engine option ক): phases, the task loop, gates, git and resume as plain code.

Every phase and every task stage is written to docs/product/STATE.md (the skill's own file) and to the
event log before and after it runs, so the run continues after a closed terminal, a shutdown or a power
cut, from the dashboard or with `/product-factory resume` in a terminal.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import config, events, intake, models_api, project, state, tasks
from ..config import DASH_DIR, read_json, write_json
from . import briefs, tools
from .agent import Agents, QuotaExhausted, Stopped, _decision, save_blocks

VERDICT = re.compile(r"VERDICT:\s*(PASS|FAIL)", re.I)
TEST = re.compile(r"TEST:\s*(PASS|FAIL)", re.I)


class Wait(Exception):
    """Stop here and wait for the user (checkpoint, research feedback, a licence to accept…)."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message


class Pause(Exception):
    pass


def log(root: Path, en: str, bn: str = "", level: str = "info") -> None:
    events.emit(root, "log", text=en, bn=bn or en, level=level)
    print(f"{events.now()} {en}", flush=True)


class Runner:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.d = self.root / DASH_DIR
        self.d.mkdir(parents=True, exist_ok=True)
        config.write_text(self.d / ".gitignore", "*\n")   # never committed, whatever the project's .gitignore says
        self.pf = config.pf_skill()
        self.il = config.il_skill()
        self.it = project.intake(self.root)
        self.lang = self.it.get("user_lang") or config.load_settings().get("language", "bn")
        self.dry = bool(os.environ.get("PFD_DRY_RUN")) or bool(self.it.get("dry_run"))
        self.caffeinate = None
        self.lock_fh = None
        self.agents: Agents | None = None

    # ------------------------------------------------------------ engine status (engine.json)
    def set_status(self, status: str, **extra) -> None:
        info = read_json(self.d / "engine.json", {}) or {}
        info.update(pid=os.getpid(), status=status, updated=events.now(), **extra)
        if status in ("running", "queued"):
            info.pop("waiting_for", None)
            info["message"] = extra.get("message", "")
        if status in ("paused", "stopped", "interrupted"):
            info["since"] = events.now()
        write_json(self.d / "engine.json", info)

    def control(self) -> dict:
        return read_json(self.d / "control.json", {}) or {}

    def check_pause(self) -> None:
        if self.control().get("pause"):
            raise Pause()

    # ------------------------------------------------------------ main loop
    def run(self) -> int:
        if not self.pf:
            self.set_status("error", message="Product Factory skill not found (install it, or set its path in the dashboard settings)")
            return 1
        import fcntl
        self.engine_lock = open(self.d / "engine.lock", "a+")
        try:
            fcntl.flock(self.engine_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(f"{events.now()} another engine is already running for this project; exiting", flush=True)
            return 0
        self.agents = Agents(self.root, self.pf, self.il, self.lang, self.dry)
        signal.signal(signal.SIGTERM, self._on_term)
        signal.signal(signal.SIGINT, self._on_term)
        self.set_status("running")
        killed = self.agents.kill_orphans()
        if killed:
            log(self.root, f"Cleaned up {killed} agent process(es) left from the last run",
                f"আগের রানের {killed}টা আধা-চালু এজেন্ট প্রসেস বন্ধ করা হলো")
        st0 = state.read(self.root)
        if st0["exists"] and st0["phase"] not in ("intake",):
            log(self.root, f"Engine started; resuming at phase {st0['phase']}", f"ইঞ্জিন চালু হলো; {st0['phase']} ধাপ থেকে আবার শুরু")
        code = 0
        try:
            while True:
                self.check_pause()
                st = state.read(self.root)
                phase = st["phase"]
                if phase == "finished":
                    if tools.has_commit(self.root) and tools.git(self.root, "status", "--porcelain")[1].strip():
                        tools.commit(self.root, "docs: run report")
                        if not self.dry:
                            tools.push(self.root)
                    self.set_status("finished")
                    break
                handler = getattr(self, "p_" + phase.replace("-", "_"), None)
                if not handler:
                    raise RuntimeError(f"unknown phase in STATE.md: {phase}")
                if phase in state.HALF2:
                    self.enter_half2()
                handler()
        except Pause:
            ctl = self.control()
            ctl.pop("pause", None)
            write_json(self.d / "control.json", ctl)
            self.set_status("paused")
            log(self.root, "Paused as asked; Continue picks up from here", "তোমার কথামতো থামল; Continue দিলে এখান থেকেই চলবে", "user")
        except Wait as w:
            self.set_status("waiting", waiting_for=w.code, message=w.message)
            log(self.root, f"Waiting for you: {w.code}" + (f" — {w.message}" if w.message else ""),
                f"তোমার জন্য অপেক্ষা: {w.code}" + (f" — {w.message}" if w.message else ""), "warn")
        except QuotaExhausted as q:
            self.set_status("waiting", waiting_for="quota", message=str(q))
            log(self.root, f"Stopped: {q}. Continue when the limit resets.", f"থামল: {q}। লিমিট রিসেট হলে Continue দাও।", "warn")
        except Stopped:
            self.set_status("stopped")
        except Exception as e:
            traceback.print_exc()
            self.set_status("error", message=f"{type(e).__name__}: {e}"[:600])
            log(self.root, f"Error: {e}", f"সমস্যা: {e}", "error")
            code = 1
        finally:
            self.leave_half2()
        return code

    def _on_term(self, *_):
        if self.agents:
            self.agents.terminate_all()
            self.agents.mark_interrupted()
        self.set_status("stopped")
        self.leave_half2()
        os._exit(0)

    # ------------------------------------------------------------ one build at a time
    def enter_half2(self) -> None:
        if self.lock_fh:
            return
        import fcntl
        config.CONFIG.mkdir(parents=True, exist_ok=True)
        self.lock_fh = open(config.BUILD_LOCK, "a+")
        queued = False
        while True:
            try:
                fcntl.flock(self.lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if not queued:
                    self.set_status("queued", message="another build is running")
                    log(self.root, "Queued: another project's build is running", "লাইনে আছে: অন্য প্রজেক্টের বিল্ড চলছে")
                    queued = True
                time.sleep(10)
                self.check_pause()
        if queued:
            self.set_status("running")
        self.lock_fh.seek(0)
        self.lock_fh.truncate()
        self.lock_fh.write(str(self.root))
        self.lock_fh.flush()
        self.caffeinate = tools.keep_awake()

    def leave_half2(self) -> None:
        if self.caffeinate:
            self.caffeinate.terminate()
            self.caffeinate = None
        if self.lock_fh:
            try:
                self.lock_fh.close()
            except OSError:
                pass
            self.lock_fh = None

    # ------------------------------------------------------------ helpers
    def phase(self, name: str, en: str, bn: str) -> None:
        state.update(self.root, Phase=name, log=en)
        events.emit(self.root, "phase", phase=name)
        log(self.root, en, bn)

    def open_comments(self, role: str) -> list[dict]:
        items = project.comments(self.root)
        return [c for c in items if c.get("status") == "open" and c.get("role") == role]

    def mark_sent(self, role: str) -> None:
        with config.file_lock(self.d / "comments.lock"):
            items = read_json(self.d / "comments.json", []) or []
            for c in items:
                if c.get("status") == "open" and c.get("role") == role:
                    c["status"] = "sent"
            write_json(self.d / "comments.json", items)

    def role(self, role: str, brief: str, key: str, task: str = "", title: str = "", base: str = "", **kw):
        """Run a role, save any `=== path ===` files it returned, and hand its open comments over."""
        comments = self.open_comments(role)
        if comments and "comments to address" not in brief:
            brief = brief + briefs.comments_block(comments)
        res = self.agents.run(role, brief, key, task=task, title=title, **kw)
        if res.ok:
            res.files = save_blocks(self.root, res.answer, base) if "===" in res.answer else []
            if comments:
                self.mark_sent(role)
        return res

    def judge(self, brief: str, key: str, want_json: bool = True):
        res = self.agents.run("judge", brief, key, fresh=True)
        if not res.ok:
            raise RuntimeError(f"orchestrator call failed: {res.error[:300]}")
        if not want_json:
            return res.answer
        return extract_json(res.answer)

    def must(self, res, what: str) -> None:
        if not res.ok:
            raise RuntimeError(f"{what} failed: {res.error[:400]}")

    def plat_list(self) -> list[str]:
        return self.it.get("platforms") or project.summary(self.root)["platforms"]

    def has_ui(self) -> bool:
        return any(p not in ("api", "cli") for p in self.plat_list())

    # ============================================================ phases (Half 1)
    def p_intake(self) -> None:
        it = self.it
        if not it.get("idea"):
            raise Wait("user-action", "The new-project wizard is not finished")
        pd = self.root / "docs/product"
        pd.mkdir(parents=True, exist_ok=True)
        state.ensure(self.root)
        state.update(self.root, log="intake started (dashboard wizard)")
        if not (pd / "DECISIONS.md").exists():
            shutil.copy(self.pf / "templates/DECISIONS.md", pd / "DECISIONS.md")
        acc = intake.detect_accounts()
        write_json(self.d / "accounts.json", acc)
        if acc.get("gh_owner") and it.get("repo") and not self.dry:
            full = f"{acc['gh_owner']}/{it['repo']}"
            if tools.repo_exists(full):
                new = f"{it['repo']}-app"
                _decision(self.root, "intake", f"Repo name {it['repo']} is taken on GitHub; using {new}", "gh repo view found it", "Yes")
                it["repo"] = new
                write_json(self.d / "intake.json", it)
        it["orchestrator"] = (read_json(pd / "models.json", {}) or {}).get("tool") or models_api.default_tool()
        config.write_text(pd / "IDEA.md", intake.render_idea(it, acc))
        config.write_text(pd / "LOCAL.md", intake.render_local(it.get("platforms", []), acc))
        if not (pd / "models.json").exists():
            tool = models_api.default_tool()
            plan = models_api.draft("product-factory", tool, models_api.default_choices("product-factory", tool))
            models_api.write_plan(self.root, plan)
        problems = []
        if not acc.get("gh_owner"):
            problems.append("gh is not signed in (the repo stays local)")
        if not acc.get("git_name") or not acc.get("git_email_set"):
            problems.append("git has no user.name / user.email")
        if problems:
            log(self.root, "Before the build: " + "; ".join(problems), "বিল্ডের আগে ঠিক করতে হবে: " + "; ".join(problems), "warn")
        rp = (it.get("research_path") or "").strip()
        if rp:
            src = Path(os.path.expanduser(rp))
            dst = pd / "research/given"
            if src.is_dir():
                shutil.copytree(src, dst / src.name, dirs_exist_ok=True)
            elif src.is_file():
                dst.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dst / src.name)
        state.update(self.root, Time_budget=(it.get("time_budget") or "none"))
        self.phase("research", "intake done; IDEA.md, LOCAL.md and the model plan written; research started",
                   "শুরুর ধাপ শেষ; IDEA.md, LOCAL.md আর মডেল প্ল্যান লেখা হলো; রিসার্চ শুরু")

    def p_research(self) -> None:
        pd = self.root / "docs/product"
        out = "docs/product/research"
        r = self.root / out
        if not self.il:
            if not (r / "REPORT.md").exists():
                log(self.root, "Idea Lab is not installed: the PM does the research (installing Idea Lab adds trends and the model panel)",
                    "Idea Lab ইনস্টল নেই: PM নিজেই রিসার্চ করবে (Idea Lab থাকলে ট্রেন্ড আর মডেল প্যানেল যোগ হয়)", "warn")
                self.must(self.role("pm", briefs.pm_research(self.root, self.pf, self.lang), "research-pm", base=""), "PM research")
            self.phase("prd", "research done (PM); PRD started", "রিসার্চ শেষ (PM); PRD শুরু")
            return
        r.mkdir(parents=True, exist_ok=True)
        if not (r / "BRIEF.md").exists():
            config.write_text(r / "BRIEF.md", intake.render_brief(self.it, self.lang))
            events.emit(self.root, "step", phase="research", step="brief")
            log(self.root, "Idea Lab: BRIEF.md written", "Idea Lab: BRIEF.md লেখা হলো")
        review = (r / "given").exists()
        if review and not (r / "REVIEW.md").exists():
            self.check_pause()
            res = self.role("analyst", briefs.analyst_review(self.root, out, self.lang), "research-analyst-review", base=out)
            self.must(res, "research review")
            if not (r / "REVIEW.md").exists():
                config.write_text(r / "REVIEW.md", res.answer)
        if not review:
            todo = [a for a in briefs.SCOUT_AREAS if not (r / "notes" / f"{a}.md").exists()]
            if todo:
                self.check_pause()
                log(self.root, f"Idea Lab: {len(todo)} scouts started ({', '.join(todo)})", f"Idea Lab: {len(todo)}টা স্কাউট শুরু ({', '.join(todo)})")

                def one(area):
                    res = self.role("scout", briefs.scout(self.root, area, out, self.lang), f"research-scout-{area}", title=area, base=out)
                    if res.ok and not (r / "notes" / f"{area}.md").exists():
                        config.write_text(r / "notes" / f"{area}.md", res.answer)
                    return area, res
                with ThreadPoolExecutor(max_workers=3) as ex:
                    results = list(ex.map(one, todo))
                failed = [a for a, res in results if not res.ok]
                if failed:
                    raise RuntimeError(f"scouts failed: {', '.join(failed)}: {results[0][1].error[:200]}")
        fj = r / "panel/features.json"
        if not (r / "FEATURES.md").exists() or not _json_ok(fj):
            self.check_pause()
            log(self.root, "Idea Lab: the analyst is turning the notes into a feature list", "Idea Lab: অ্যানালিস্ট নোট থেকে ফিচার তালিকা বানাচ্ছে")
            res = self.role("analyst", briefs.analyst_features(self.root, out, self.il, self.lang, review), "research-analyst", base=out)
            self.must(res, "feature list")
            if not _json_ok(fj):
                res = self.role("analyst", f"panel/features.json did not parse as JSON. Return it again, fixed, under `=== panel/features.json ===`.", "research-analyst", base=out)
                self.must(res, "features.json")
                if not _json_ok(fj):
                    raise RuntimeError("the analyst's panel/features.json does not parse")
        if not (r / "panel/summary.json").exists():
            self.check_pause()
            self.run_panel(r / "panel")
        if not (r / "REPORT.md").exists():
            self.check_pause()
            res = self.role("analyst", briefs.analyst_report(self.root, out, self.il, self.lang), "research-analyst", base=out)
            self.must(res, "research report")
            try:
                chk = self.judge(briefs.judge_report_check(out), "research-check")
                if not chk.get("ok") and chk.get("problems"):
                    log(self.root, "Orchestrator sent the report back once: " + "; ".join(chk["problems"])[:300],
                        "অর্কেস্ট্রেটর রিপোর্ট একবার ফেরত পাঠাল: " + "; ".join(chk["problems"])[:300])
                    self.must(self.role("analyst", briefs.analyst_fix(chk["problems"]), "research-analyst", base=out), "report fix")
            except (ValueError, RuntimeError) as e:
                log(self.root, f"Report check skipped: {e}", f"রিপোর্ট চেক বাদ গেল: {e}", "warn")
        if review and not (self.d / "research_feedback.json").exists():
            raise Wait("research-feedback", "Your research was reviewed and the gaps filled; look at the research and say what to change, or continue")
        fb = read_json(self.d / "research_feedback.json", {}) or {}
        if fb.get("text"):
            config.write_text(r / "USER-FEEDBACK.md", f"# The user's feedback on the research\n\n{fb['text']}\n")
        self.phase("prd", "research done (Idea Lab); PRD started", "রিসার্চ শেষ (Idea Lab); PRD শুরু")

    def run_panel(self, panel_dir: Path) -> None:
        key = "research-panel"
        log(self.root, "Idea Lab: the model panel is voting", "Idea Lab: মডেল প্যানেল ভোট দিচ্ছে")
        if self.dry:
            feats = json.loads((panel_dir / "features.json").read_text(encoding="utf-8"))
            models = ["claude-opus-5-5", "gpt-6.2-astra", "gemini-4-neon-high"]
            rows = [{"id": f["id"], "name": f.get("name", ""), "group": f.get("group", ""),
                     "votes": {m: {"verdict": v, "why": "dry run"} for m, v in zip(models, ["must", "should", "must"] if i < 3 else ["could", "skip", "must"])},
                     "score": 2.6 if i < 3 else 1.3, "consensus": "must", "agreement": 0.67, "split": i >= 3, "counts": {}}
                    for i, f in enumerate(feats)]
            write_json(panel_dir / "summary.json", {"models_asked": models, "models_answered": models, "errors": {}, "features": rows,
                                                    "missing": [{"key": "widgets", "count": 2, "mentions": [{"model": models[0], "name": "Widgets", "why": "users ask"}]}],
                                                    "overall": {}})
            config.write_text(panel_dir / "SUMMARY.md", "# Panel summary — dry run\n")
            return
        logp = self.d / "agents" / "research-panel#1.log"
        self.agents._set_agent("research-panel#1", role="panel", model="several", model_name="Model panel", company="", task="", status="running",
                               started=events.now(), key=key, last="")
        events.emit(self.root, "agent_start", key="research-panel#1", role="panel", model="several", company="")
        t0 = time.time()
        with open(logp, "w", encoding="utf-8") as lf:
            p = subprocess.Popen([sys.executable, str(self.il / "tools/panel.py"), "--dir", str(panel_dir)], cwd=self.root,
                                 stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            self.agents._set_agent("research-panel#1", pid=p.pid)
            while p.poll() is None:
                time.sleep(2)
                if self.agents.stop_flag.is_set():
                    os.killpg(p.pid, signal.SIGTERM)
                    raise Stopped()
        secs = round(time.time() - t0)
        ok = p.returncode in (0, 2) and (panel_dir / "summary.json").exists()
        self.agents._set_agent("research-panel#1", status="done" if ok else "failed", seconds=secs, ended=events.now())
        events.emit(self.root, "agent_end", key="research-panel#1", role="panel", model="several", company="", ok=ok, seconds=secs, tokens=0)
        if p.returncode == 2:
            log(self.root, "Fewer than 3 panel models answered; the report says so", "৩টার কম মডেল উত্তর দিয়েছে; রিপোর্টে লেখা থাকবে", "warn")
        if not ok:
            raise RuntimeError("the model panel failed; see the panel log on the Agents page")

    def p_prd(self) -> None:
        pd = self.root / "docs/product"
        if not (pd / "PRD.md").exists() or self.open_comments("pm"):
            self.check_pause()
            res = self.role("pm", briefs.pm_prd(self.root, self.pf, self.lang), "prd-pm")
            self.must(res, "PRD")
            if not (pd / "PRD.md").exists():
                config.write_text(pd / "PRD.md", res.answer)
        self.phase("design-and-stack", "PRD done; design and stack started", "PRD শেষ; ডিজাইন আর stack শুরু")

    def p_design_and_stack(self) -> None:
        pd = self.root / "docs/product"
        jobs = []
        mocks = pd / "design/mockups"
        has_mocks = mocks.is_dir() and any(mocks.glob("*.png"))
        need_design = self.has_ui() and (not (pd / "DESIGN.md").exists() or not has_mocks)
        if need_design:
            jobs.append(("designer", briefs.designer(self.root, self.pf, self.lang), "design-designer"))
        if not self.has_ui():
            log(self.root, "No UI (only api/cli): designer skipped", "UI নেই (শুধু api/cli): ডিজাইনার বাদ")
        if not (pd / "STACK.md").exists():
            jobs.append(("architect", briefs.architect_stack(self.root, self.pf, self.lang), "stack-architect"))
        if jobs:
            self.check_pause()
            log(self.root, "Designer and architect started in parallel" if len(jobs) == 2 else f"{jobs[0][0]} started",
                "ডিজাইনার আর আর্কিটেক্ট একসাথে শুরু" if len(jobs) == 2 else f"{jobs[0][0]} শুরু")
            with ThreadPoolExecutor(max_workers=2) as ex:
                results = list(ex.map(lambda j: (j[0], self.role(j[0], j[1], j[2])), jobs))
            for name, res in results:
                self.must(res, name)
            if not (pd / "STACK.md").exists():
                raise RuntimeError("the architect did not write STACK.md")
        missing = tools.check_tools(self.root)
        write_json(self.d / "missing_tools.json", missing)
        if missing:
            log(self.root, f"Tools missing on this computer: {', '.join(missing)}", f"এই কম্পিউটারে নেই: {', '.join(missing)}", "warn")
        self.phase("checkpoint", "design and stack done; checkpoint prepared", "ডিজাইন আর stack শেষ; চেকপয়েন্ট তৈরি")

    def p_checkpoint(self) -> None:
        st = state.read(self.root)
        if st["approved"]:
            self.phase("skeleton", "approved; skeleton started", "অনুমোদন পাওয়া গেছে; স্কেলেটন শুরু")
            return
        cr = read_json(self.d / "change_request.json", None)
        if cr and cr.get("text"):
            self.apply_change(cr["text"])
            (self.d / "change_request.json").unlink(missing_ok=True)
            (self.d / "checkpoint.json").unlink(missing_ok=True)
        cp = read_json(self.d / "checkpoint.json", None)
        pd = self.root / "docs/product"
        newest = max((p.stat().st_mtime for p in (pd / "PRD.md", pd / "DESIGN.md", pd / "STACK.md") if p.exists()), default=0)
        if not cp or cp.get("_mtime", 0) < newest:
            missing = read_json(self.d / "missing_tools.json", []) or []
            acc = read_json(self.d / "accounts.json", {}) or {}
            log(self.root, "Orchestrator is checking that PRD, design and stack agree", "অর্কেস্ট্রেটর দেখছে PRD, ডিজাইন আর stack মিলছে কি না")
            cp = self.judge(briefs.judge_checkpoint(self.root, self.lang, missing, acc.get("gh_owner", "")), "checkpoint")
            flags = read_json(self.d / "flags.json", {}) or {}
            if cp.get("send_back_designer") and cp.get("designer_problems") and not flags.get("designer_sent_back") and self.has_ui():
                flags["designer_sent_back"] = True
                write_json(self.d / "flags.json", flags)
                log(self.root, "Mockups sent back to the designer once: " + "; ".join(cp["designer_problems"])[:300],
                    "মকআপ একবার ডিজাইনারের কাছে ফেরত গেল: " + "; ".join(cp["designer_problems"])[:300])
                self.must(self.role("designer", briefs.designer_fix(cp["designer_problems"]), "design-designer"), "designer fix")
                cp = self.judge(briefs.judge_checkpoint(self.root, self.lang, missing, acc.get("gh_owner", "")), "checkpoint")
            mock = pd / "design/mockups"
            cp["mockups"] = [p.relative_to(self.root).as_posix() for p in sorted(mock.glob("*.png"))] if mock.is_dir() else []
            cp["missing_tools"] = missing
            cp["owner"] = acc.get("gh_owner", "")
            cp["_mtime"] = time.time()
            write_json(self.d / "checkpoint.json", cp)
        state.update(self.root, Phase="checkpoint")
        raise Wait("checkpoint", "")

    def apply_change(self, text: str) -> None:
        log(self.root, f"Applying your change: {text}", f"তোমার বদল করা হচ্ছে: {text}")
        route = self.judge(briefs.judge_change(text, self.has_ui()), "change")
        jobs = []
        if route.get("pm"):
            jobs.append(("pm", briefs.change_request(route["pm"] + f" (the user said: {text})", "docs/product/PRD.md"), "prd-pm"))
        if route.get("designer") and self.has_ui():
            jobs.append(("designer", briefs.change_request(route["designer"] + f" (the user said: {text})", "docs/product/DESIGN.md and the mockups (render the PNGs again)"), "design-designer"))
        if route.get("architect"):
            jobs.append(("architect", briefs.change_request(route["architect"] + f" (the user said: {text})", "docs/product/STACK.md (stack mode: no project files)"), "stack-architect"))
        for name, brief, key in jobs:  # PM first: design and stack follow the PRD
            self.must(self.role(name, brief, key), f"{name} change")
        if any(j[0] == "architect" for j in jobs):
            write_json(self.d / "missing_tools.json", tools.check_tools(self.root))
        state.update(self.root, log=f"checkpoint change applied: {text[:120]}")

    # ============================================================ phases (Half 2)
    def p_skeleton(self) -> None:
        st = state.read(self.root)
        pd = self.root / "docs/product"
        acc = read_json(self.d / "accounts.json", {}) or intake.detect_accounts()
        if not st["fields"].get("Start time") or st["fields"].get("Start time") in ("-", ""):
            stack = "; ".join(project.summary(self.root)["stack"]) or "-"
            state.update(self.root, Start_time=state.stamp(), Stack=stack)
        if tools.has_commit(self.root):
            if "local only" in (st["repo"] or "").lower() or st["repo"] in ("", "-"):
                self.make_repo(acc)
            self.after_skeleton()
            return
        # no commit yet: a half-made skeleton is cleared and made again (resume rule)
        if any(p for p in self.root.iterdir() if not p.name.startswith(".") and p.name != "docs"):
            log(self.root, "Clearing a half-made skeleton before starting it again", "আধা-বানানো স্কেলেটন মুছে আবার শুরু")
            if tools.is_repo(self.root):
                tools.git(self.root, "clean", "-fdx", "-e", "docs/product")
            else:
                for p in self.root.iterdir():
                    if p.name.startswith(".") or p.name == "docs":
                        continue
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
        self.check_pause()
        log(self.root, "Architect is building the skeleton", "আর্কিটেক্ট স্কেলেটন বানাচ্ছে")
        self.must(self.role("architect", briefs.architect_skeleton(self.root, self.pf, self.lang), "skeleton-architect"), "skeleton")
        if not (pd / "TASKS.md").exists():
            raise RuntimeError("the architect did not write TASKS.md")
        glog = self.d / "gates.log"
        for attempt in range(1, 4):
            err = ""
            for comp in tools.components(self.root):
                for c in tools.step_cmds(comp, "install"):
                    ok, out = tools.run_cmd(self.root, comp, c["cmd"], timeout=3600, log=glog)
                    if not ok:
                        err = f"install failed for {comp['name']}:\n$ {c['cmd']}\n{out}"
                        break
                if err:
                    break
                for plat in tools.platforms_buildable_here(comp["platforms"]) or [None]:
                    ok, e, _ = tools.gates(self.root, comp, True, plat, glog)
                    if not ok:
                        err = f"{comp['name']}: {e}"
                        break
                if err:
                    break
            if not err:
                break
            if _needs_user(err):
                raise Wait("user-action", "The skeleton gates need you: " + _needs_user(err))
            if attempt == 3:
                raise Wait("user-action", f"The skeleton gates still fail after 3 tries:\n{err[-600:]}")
            log(self.root, f"Skeleton gates failed (try {attempt}); back to the architect", f"স্কেলেটনের গেট ফেল (চেষ্টা {attempt}); আর্কিটেক্টের কাছে ফেরত")
            self.must(self.role("architect", briefs.gate_fix(err), "skeleton-architect"), "skeleton fix")
        # repo
        tools.ensure_gitignore(self.root)
        if not tools.is_repo(self.root):
            tools.git(self.root, "init", "-b", "main")
        h = tools.commit(self.root, "chore: project skeleton")
        log(self.root, f"Skeleton committed ({h})", f"স্কেলেটন commit হলো ({h})")
        self.make_repo(acc)
        self.after_skeleton()

    def make_repo(self, acc: dict) -> None:
        owner = acc.get("gh_owner", "")
        repo = self.it.get("repo") or intake.slug(self.it.get("name", self.root.name))
        if self.dry:
            state.update(self.root, Repo="local only (dry run)")
            return
        user = tools.gh_user()
        if not user or (owner and user != owner):
            state.update(self.root, Repo="local only")
            _decision(self.root, "skeleton", "Repo kept local; commits stay on this computer", f"gh is signed in as '{user or 'nobody'}', not {owner}", "Yes")
            log(self.root, "gh is not signed in as the owner: commits stay local", "gh এ মালিকের অ্যাকাউন্ট সাইন-ইন নেই: commit লোকালেই থাকবে", "warn")
            return
        ok, out = tools.git(self.root, "remote")
        if out.strip():
            tools.push(self.root)
            return
        ok, out = tools.create_repo(self.root, f"{user}/{repo}")
        if ok:
            url = f"https://github.com/{user}/{repo}"
            state.update(self.root, Repo=f"{url} (private)", log=f"repo created and pushed: {url}")
            log(self.root, f"Private repo created and pushed: {url}", f"Private repo বানিয়ে push হলো: {url}")
        else:
            state.update(self.root, Repo="local only")
            log(self.root, f"Repo could not be created: {out[-200:]}", f"Repo বানানো গেল না: {out[-200:]}", "warn")

    def after_skeleton(self) -> None:
        tl = tasks.parse(self.root)
        c = tasks.counts(tl)
        self.phase("build", f"skeleton done; {c['total']} tasks; build loop started",
                   f"স্কেলেটন শেষ; {c['total']}টা টাস্ক; বিল্ড লুপ শুরু")
        self.write_counts()

    def write_counts(self, **extra) -> None:
        c = tasks.counts(tasks.parse(self.root))
        state.update(self.root, Done=f"{c['done']} · Blocked: {c['blocked']} · Skipped: {c['skipped']} · Todo: {c['todo'] + c['in-progress']}", **extra)

    # ------------------------------------------------------------ build loop
    def budget_passed(self) -> bool:
        st = state.read(self.root)
        tb = (st["fields"].get("Time budget") or "").split("(")[0].strip().lower()
        start = st["fields"].get("Approved for build", "")
        m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", start or "")
        if not tb or tb == "none" or not m:
            return False
        t0 = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M"))
        hours = re.match(r"(\d+(?:\.\d+)?)\s*(h|hour|ঘণ্টা)", tb)
        by = re.search(r"by\s*(\d{1,2}):(\d{2})", tb)
        if hours:
            end = t0 + float(hours.group(1)) * 3600
        elif by:
            lt = time.localtime(t0)
            end = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, int(by.group(1)), int(by.group(2)), 0, 0, 0, -1))
            if end < t0:
                end += 86400
        else:
            return False
        return time.time() > t0 + 0.8 * (end - t0)

    def p_build(self) -> None:
        st = state.read(self.root)
        ctl = self.control()
        # "restart this task" from the dashboard: park the work and forget the agents' conversations
        if ctl.get("restart_task"):
            tid = ctl.pop("restart_task")
            write_json(self.d / "control.json", ctl)
            tools.stash(self.root, f"{tid} restart")
            self.forget_sessions(tid)
            if tasks.get(self.root, tid):
                tasks.set_status(self.root, tid, "in-progress")
            state.update(self.root, Current_task=tid, Stage="coder", Round="1", log=f"{tid} restarted from the coder at the user's request")
            st = state.read(self.root)
        # resume a task that was in the middle
        cur = next((t for t in tasks.parse(self.root) if t["status"] == "in-progress"), None)
        if cur:
            h = tools.find_task_commit(self.root, cur["id"])
            if h:
                tools.push(self.root)
                self.finish_task(cur, h, resumed=True)
            else:
                self.forget_sessions(cur["id"])
                if tools.stash(self.root, f"{cur['id']} resume"):
                    log(self.root, f"{cur['id']}: half-done changes parked (git stash); restarting at the coder",
                        f"{cur['id']}: অর্ধেক কাজ stash করে রাখা হলো; কোডার থেকে আবার শুরু")
        consecutive = _int(st["fields"].get("Consecutive blocked"))
        while True:
            self.check_pause()
            tl = tasks.parse(self.root)
            todo = [t for t in tl if t["status"] in ("todo", "in-progress")]
            if not todo:
                break
            fixes = self.fix_ids()
            if (self.budget_passed() or consecutive >= 3) and any(t["id"] in fixes for t in todo):
                todo = [t for t in todo if t["id"] in fixes]   # fix tasks still run after a stop
            elif self.budget_passed():
                log(self.root, "80% of the time budget has passed: no new features; going to design QA and release",
                    "সময়ের ৮০% শেষ: নতুন ফিচার আর না; ডিজাইন QA আর রিলিজে যাচ্ছি", "warn")
                _decision(self.root, "build", f"Stopped starting new tasks ({len(todo)} left)", "80 % of the time budget passed")
                break
            elif consecutive >= 3:
                log(self.root, "Three tasks blocked in a row: stopping the build loop", "পরপর ৩টা টাস্ক আটকে গেল: বিল্ড লুপ থামানো হলো", "warn")
                break
            t = todo[0]
            bad = [d for d in t["depends"] if (tasks.get(self.root, d) or {}).get("status") in ("blocked", "skipped")]
            if bad:
                tasks.set_status(self.root, t["id"], "skipped")
                tasks.add_note(self.root, t["id"], f"skipped: depends on {', '.join(bad)}")
                log(self.root, f"{t['id']} skipped (depends on {', '.join(bad)})", f"{t['id']} স্কিপ ({', '.join(bad)} এর উপর নির্ভর করে)")
                self.write_counts()
                continue
            outcome = self.run_task(t)
            consecutive = consecutive + 1 if outcome == "blocked" else 0
            state.update(self.root, Consecutive_blocked=str(consecutive))
            if outcome == "done":
                n = _int(state.read(self.root)["fields"].get("Tasks since regression")) + 1
                state.update(self.root, Tasks_since_regression=str(n))
                if n >= 5:
                    self.regression()
        state.update(self.root, Consecutive_blocked="0")
        self.phase("design-qa", "build loop done; design QA next", "বিল্ড লুপ শেষ; এরপর ডিজাইন QA")

    def forget_sessions(self, tid: str) -> None:
        """Old agents are gone after a stash (build.md, Resume): drop their conversations."""
        p = self.root / "docs/product/.workers.json"
        wj = read_json(p, {}) or {}
        keep = {k: v for k, v in wj.items() if not k.startswith(f"{tid}-")}
        if len(keep) != len(wj):
            write_json(p, keep)

    def fix_ids(self) -> set:
        return set(read_json(self.d / "fix_tasks.json", []) or [])

    def run_task(self, t: dict) -> str:
        """build.md step 7: coder → gates and one debug build → reviewer and QA in parallel → commit + push."""
        tid = t["id"]
        st = state.read(self.root)
        rnd = st["round"] if st["current_task"] == tid and st["round"] else 1
        comp = tools.component_for(self.root, t["component"], t["qa_platform"])
        if not comp and tools.components(self.root):
            log(self.root, f"{tid}: no STACK.md component matches '{t['component']}'; gates use the first component",
                f"{tid}: STACK.md এ '{t['component']}' component মেলেনি; প্রথম component এর গেট চলবে", "warn")
            comp = tools.components(self.root)[0]
        coder_role = "coder-light" if t["size"].upper() == "S" else "coder"
        rev_role = "reviewer-deep" if t["size"].upper() == "L" else "reviewer"
        default_plat = ((comp or {}).get("platforms") or ["cli"])[0]
        platform = (re.split(r"[,\s]+", t["qa_platform"].strip())[0] if t["qa_platform"].strip() else default_plat).lower()
        tasks.set_status(self.root, tid, "in-progress")
        state.update(self.root, Current_task=tid, Stage="coder", Round=str(rnd), log=f"{tid} started (round {rnd})")
        log(self.root, f"{tid} started: {t['title']}", f"{tid} শুরু: {t['title']}")
        t0 = time.time()
        fix = None
        need = {"review": True, "qa": True}
        qa_retries = 0
        checkers_only = False          # a QA re-run after a missed tap skips the coder and the gates
        stack_section = _stack_section(self.root, comp["name"] if comp else "")
        glog = self.d / "gates.log"
        artifact = ""
        while rnd <= 3:
            if not checkers_only:
                state.update(self.root, Stage="coder", Round=str(rnd))
                events.emit(self.root, "task_stage", task=tid, stage="coder", round=rnd)
                brief = briefs.coder(self.root, t, comp, stack_section, self.lang) if not fix else briefs.coder_fix(fix)
                res = self.role(coder_role, brief, f"{tid}-coder", task=tid, title=t["title"])
                if not res.ok:
                    fix = f"Your last run ended with an error: {res.error[:500]}. Finish the task."
                    rnd += 1
                    continue
                state.update(self.root, Stage="gates")
                events.emit(self.root, "task_stage", task=tid, stage="gates", round=rnd)
                if comp:
                    ok, err, artifact = tools.gates(self.root, comp, True, platform, glog)
                    if not ok:
                        if _needs_user(err):
                            return self.block(t, f"needs the user: {_needs_user(err)}")
                        events.emit(self.root, "task_stage", task=tid, stage="gates", round=rnd, verdict="FAIL")
                        log(self.root, f"{tid} gates failed (round {rnd}); back to the coder", f"{tid} গেট ফেল (রাউন্ড {rnd}); কোডারের কাছে ফেরত")
                        fix = err
                        rnd += 1
                        continue
            checkers_only = False
            state.update(self.root, Stage="review+qa")
            events.emit(self.root, "task_stage", task=tid, stage="review+qa", round=rnd)
            with ThreadPoolExecutor(max_workers=2) as ex:
                jobs = {}
                if need["review"]:
                    jobs["review"] = ex.submit(self.role, rev_role, briefs.reviewer(self.root, t), f"{tid}-reviewer", task=tid, title=t["title"])
                if need["qa"]:
                    jobs["qa"] = ex.submit(self.role, "qa", briefs.qa(self.root, self.pf, t, platform, artifact), f"{tid}-qa", task=tid, title=t["title"])
                out = {k: f.result() for k, f in jobs.items()}
            fixes = []
            rev_ok = not need["review"]
            qa_ok = not need["qa"]
            if "review" in out:
                r = out["review"]
                self.save_report(tid, f"reviewer-r{rnd}", r.answer or r.error)
                v = VERDICT.findall(r.answer or "")
                rev_ok = r.ok and bool(v) and v[-1].upper() == "PASS"
                if rev_ok:
                    polish = _section(r.answer, "polish")
                    if polish:
                        _append_polish(self.root, tid, polish)
                else:
                    fixes.append("Reviewer must-fix:\n" + (_section(r.answer, "must") or (r.answer or r.error)[-3000:]))
            if "qa" in out:
                q = out["qa"]
                self.save_report(tid, f"qa-r{rnd}", q.answer or q.error)
                v = TEST.findall(q.answer or "")
                qa_ok = q.ok and bool(v) and v[-1].upper() == "PASS"
                if not qa_ok and q.ok and qa_retries < 2:
                    try:
                        kind = self.judge(briefs.judge_qa_kind(q.answer), f"qa-kind-{tid}").get("kind")
                    except (ValueError, RuntimeError):
                        kind = "bug"
                    if kind == "missed-interaction":
                        qa_retries += 1
                        log(self.root, f"{tid}: QA missed a tap, not a product bug; QA runs again",
                            f"{tid}: QA ট্যাপ মিস করেছে, প্রোডাক্টের ভুল না; QA আবার চালানো হচ্ছে")
                        if rev_ok:
                            need = {"review": False, "qa": True}
                            checkers_only = True
                            continue
                if not qa_ok:
                    fixes.append("QA failures:\n" + (q.answer or q.error)[-3000:])
            events.emit(self.root, "task_stage", task=tid, stage="verdict", round=rnd,
                        verdict=f"review {'PASS' if rev_ok else 'FAIL'} · QA {'PASS' if qa_ok else 'FAIL'}")
            if rev_ok and qa_ok:
                msg = f"feat({(comp or {}).get('name', 'app')}): {tid} {t['title']}"
                h = tools.commit(self.root, msg[:120])
                pushed = tools.push(self.root) if not self.dry else False
                state.update(self.root, Stage="committed")
                self.finish_task(t, h, seconds=time.time() - t0, rounds=rnd, pushed=pushed)
                return "done"
            log(self.root, f"{tid} round {rnd}: {'review FAIL ' if not rev_ok else ''}{'QA FAIL' if not qa_ok else ''}; fixes sent to the coder",
                f"{tid} রাউন্ড {rnd}: {'রিভিউ FAIL ' if not rev_ok else ''}{'QA FAIL' if not qa_ok else ''}; ফিক্স লিস্ট কোডারের কাছে গেল")
            fix = "\n\n".join(fixes)
            # re-run the checker that failed; QA also runs again after any code change, since a fix for
            # the reviewer usually touches what QA saw (build.md: unless the fix touched the other's area)
            need = {"review": not rev_ok, "qa": True}
            rnd += 1
            state.update(self.root, Round=str(rnd) if rnd <= 3 else "3")
        return self.block(t, "still failing after 3 rounds")

    def finish_task(self, t: dict, h: str | None, seconds: float = 0, rounds: int = 1, resumed: bool = False, pushed: bool = False) -> None:
        tid = t["id"]
        tasks.set_status(self.root, tid, "done")
        tasks.add_note(self.root, tid, f"Done in {rounds} round(s), commit {h or '-'}.")
        state.update(self.root, Current_task="-", Stage="-", Round="-", log=f"{tid} done ({h})")
        events.emit(self.root, "task_done", task=tid, commit=h, seconds=round(seconds), rounds=rounds)
        log(self.root, f"{tid} commit `{h}`" + (" pushed" if pushed else "") + (" (found after resume)" if resumed else ""),
            f"{tid} commit `{h}`" + (" push হয়েছে" if pushed else "") + (" (resume এর পর পাওয়া গেছে)" if resumed else ""))
        self.write_counts()

    def block(self, t: dict, reason: str) -> str:
        tid = t["id"]
        parked = tools.stash(self.root, tid)   # first, so a crash here never leaves the work to be committed
        self.forget_sessions(tid)
        tasks.set_status(self.root, tid, "blocked")
        tasks.add_note(self.root, tid, f"Blocked: {reason}." + (" Work stashed." if parked else ""))
        state.update(self.root, Current_task="-", Stage="-", Round="-", log=f"{tid} blocked: {reason}" + (" (work stashed)" if parked else ""))
        events.emit(self.root, "task_blocked", task=tid, reason=reason)
        log(self.root, f"{tid} blocked: {reason}", f"{tid} আটকে গেল: {reason}", "warn")
        self.write_counts()
        return "blocked"

    def save_report(self, tid: str, name: str, text: str) -> None:
        config.write_text(self.d / "reports" / f"{tid}-{name}.md", text or "")

    def regression(self) -> None:
        st = state.read(self.root)
        n = 1 + sum(1 for e in events.read(self.root, types={"regression"}))
        log(self.root, f"Regression {n} started", f"রিগ্রেশন {n} শুরু")
        glog = self.d / "gates.log"
        plats = []
        for comp in tools.components(self.root):
            for plat in tools.platforms_buildable_here(comp["platforms"]):
                b = tools.debug_build(comp, plat)
                if b:
                    tools.run_cmd(self.root, comp, b["cmd"], timeout=3600, log=glog)
                plats.append(plat)
        res = self.role("qa", briefs.qa_regression(self.root, self.pf, n, plats, self.it.get("languages", [])), f"regression-{n}-qa")
        if not res.ok:
            raise RuntimeError(f"regression QA could not run: {res.error[:300]}")
        events.emit(self.root, "regression", n=n, ok=res.ok)
        passed = res.ok and TEST.search(res.answer or "") and TEST.findall(res.answer)[-1].upper() == "PASS"
        self.save_report(f"regression-{n}", "qa", res.answer or res.error)
        if not passed and res.ok:
            self.add_fix_tasks("regression QA", res.answer, f"R{n}")
        state.update(self.root, Tasks_since_regression="0", log=f"regression-{n} {'PASS' if passed else 'FAIL'}")
        log(self.root, f"Regression {n}: {'PASS' if passed else 'FAIL, fix tasks added'}", f"রিগ্রেশন {n}: {'PASS' if passed else 'FAIL, ফিক্স টাস্ক যোগ হলো'}")

    def add_fix_tasks(self, source: str, report: str, prefix: str) -> int:
        comps = [c["name"] for c in tools.components(self.root)]
        try:
            blocks = self.judge(briefs.judge_fix_tasks(source, report, f"{prefix}a", comps), f"fix-tasks-{prefix}", want_json=False)
        except RuntimeError:
            return 0
        blocks = re.sub(r"^```\w*\n|\n```\s*$", "", (blocks or "").strip())
        if "### " not in blocks:
            return 0
        tl = tasks.parse(self.root)
        have = {t["id"] for t in tl}
        ids = re.findall(r"^###\s+([A-Za-z]*\d+[A-Za-z0-9.\-]*)", blocks, re.M)
        if ids and all(i in have for i in ids):
            return 0   # already added before a crash
        new_ids = [i for i in ids if i not in have]
        write_json(self.d / "fix_tasks.json", sorted(self.fix_ids() | set(new_ids)))
        cur = state.read(self.root)["current_task"]
        after = cur if cur not in ("-", "") else next((t["id"] for t in reversed(tl) if t["status"] == "done"), None)
        tasks.insert_after(self.root, after, blocks)
        n = blocks.count("### ")
        log(self.root, f"{n} fix task(s) added from {source}", f"{source} থেকে {n}টা ফিক্স টাস্ক যোগ হলো")
        return n

    def p_design_qa(self) -> None:
        st = state.read(self.root)
        if (st["fields"].get("Design QA done") or "").lower().startswith("yes") or not self.has_ui():
            if not self.has_ui():
                log(self.root, "No UI: design QA skipped", "UI নেই: ডিজাইন QA বাদ")
            self.phase("release", "design QA done; release prep started", "ডিজাইন QA শেষ; রিলিজের প্রস্তুতি শুরু")
            return
        self.check_pause()
        res = self.role("designer", briefs.designer_qa(self.root), "designqa-designer")
        self.must(res, "design QA")
        self.save_report("design-qa", "designer", res.answer)
        nice = [ln for ln in res.answer.splitlines() if re.search(r"\bnice\b", ln, re.I)]
        if nice:
            _append_polish(self.root, "design-QA", "\n".join(nice))
        n = self.add_fix_tasks("design QA", res.answer, "D1") if re.search(r"must", res.answer, re.I) else 0
        state.update(self.root, Design_QA_done="yes", log=f"design QA done; {n} must-fix task(s)")
        if n:
            self.phase("build", f"design QA added {n} fix task(s); back to the build loop", f"ডিজাইন QA থেকে {n}টা ফিক্স টাস্ক; আবার বিল্ড লুপে")
        else:
            self.phase("release", "design QA done; release prep started", "ডিজাইন QA শেষ; রিলিজের প্রস্তুতি শুরু")

    def p_release(self) -> None:
        self.check_pause()
        res = self.role("release", briefs.release(self.root, self.pf, self.lang), "release-release")
        self.must(res, "release prep")
        if tools.is_repo(self.root):
            h = tools.commit(self.root, "chore(release): store assets, deploy files and release checklist")
            if not self.dry:
                tools.push(self.root)
            log(self.root, f"Release files committed ({h})", f"রিলিজ ফাইল commit হলো ({h})")
        self.phase("report", "release prep done; writing the report", "রিলিজের প্রস্তুতি শেষ; রিপোর্ট লেখা হচ্ছে")

    def p_report(self) -> None:
        pd = self.root / "docs/product"
        self.judge(briefs.judge_report(self.root, self.pf, self.lang), "report", want_json=False)
        if not (pd / "REPORT.md").exists():
            raise RuntimeError("REPORT.md was not written")
        self.phase("finished", "run finished; REPORT.md written", "রান শেষ; REPORT.md লেখা হয়েছে")
        if tools.is_repo(self.root):
            tools.commit(self.root, "docs: run report")
            if not self.dry:
                tools.push(self.root)
        self.set_status("finished")


# ---------------------------------------------------------------- small parsers

def extract_json(text: str) -> dict:
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", (text or "").strip())
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the answer")
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(text[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unfinished JSON object")


def _int(v) -> int:
    m = re.match(r"\d+", str(v or "").strip())
    return int(m.group()) if m else 0


def _json_ok(p: Path) -> bool:
    try:
        json.loads(p.read_text(encoding="utf-8"))
        return True
    except (OSError, ValueError):
        return False


def _section(text: str, name: str) -> str:
    """The numbered list under a heading such as 'Must-fix' or 'Polish' in a reviewer's answer."""
    m = re.search(rf"^[#*\s]*{name}[\w\s\-]*:?\**\s*$|^[#*\s]*{name}[\w\s\-]*:", text, re.I | re.M)
    if not m:
        return ""
    rest = text[m.end():]
    end = re.search(r"^[#*\s]*(must[\w\s\-]*|polish[\w\s\-]*|verdict)\b.*$", rest, re.I | re.M)
    body = (rest[: end.start()] if end else rest).strip()
    return "" if re.fullmatch(r"(none|-|n/a|nothing)\.?", body, re.I) else body


def _append_polish(root: Path, tid: str, text: str) -> None:
    p = Path(root) / "docs/product/POLISH.md"
    if not p.exists():
        config.write_text(p, "# Polish backlog (non-blocking nits from review/QA)\n\n")
    items = [re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", ln).strip() for ln in text.splitlines() if ln.strip()]
    with open(p, "a", encoding="utf-8") as f:
        for it in items:
            if it:
                f.write(f"- {tid}: {it}\n")


def _stack_section(root: Path, comp: str) -> str:
    p = Path(root) / "docs/product/STACK.md"
    if not p.exists():
        return ""
    text = p.read_text(encoding="utf-8")
    m = re.search(rf"^### {re.escape(comp)}\b.*?(?=^### |^## |\Z)", text, re.M | re.S) if comp else None
    return (m.group(0) if m else text)[:6000]


NEEDS_USER = [
    (re.compile(r"licen[cs]es? (not accepted|have not been accepted)|sdkmanager --licenses|accept the (sdk )?licen", re.I), "accept the Android SDK licences (sdkmanager --licenses)"),
    (re.compile(r"xcodebuild -license|agree to the xcode", re.I), "accept the Xcode licence (sudo xcodebuild -license)"),
    (re.compile(r"command not found|No such file or directory: '(flutter|node|npm|python3|go|cargo)'", re.I), "install a missing tool (see the gate output)"),
    (re.compile(r"not logged in|authentication required|gh auth login", re.I), "sign in (see the gate output)"),
]


def _needs_user(err: str) -> str:
    for rx, what in NEEDS_USER:
        if rx.search(err or ""):
            return what
    return ""
