#!/usr/bin/env python3
"""Run one role's job on any company's model through its own command-line tool.

    python3 worker.py --model gemini-4-neon-high --role roles/coder.md --brief brief.md \
        --cwd /path/to/project --key T05 [--state docs/product/.workers.json] [--timeout 3600]

The role's instructions and the brief go to the model; it works in --cwd with full permissions,
like a subagent. --key keeps a conversation per task: run again with the same key (for a fix
round) and the model continues where it stopped instead of reading everything again.
Prints the model's final answer. Exit codes: 0 done, 3 quota or rate limit (use the fallback
model), 1 other error. Shared by product-factory and idea-lab (keep both copies identical).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUOTA = re.compile(r"quota|rate.?limit|usage limit|resource.?exhausted|\b429\b", re.I)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def model_entry(model_id: str) -> dict:
    for m in json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))["models"]:
        if m["id"] == model_id:
            return m
    sys.exit(f"unknown model {model_id} (see catalog.json)")


def build(m: dict, role: str, brief: str, session: str | None, out: Path) -> list[str]:
    prompt = f"{role.strip()}\n\n---\n\nYOUR BRIEF\n\n{brief.strip()}\n"
    if m["cli"] == "claude":
        cmd = ["claude", "-p", "--model", m["model"], "--permission-mode", "bypassPermissions",
               "--output-format", "json"]
        if m.get("effort"):
            cmd += ["--effort", m["effort"]]
        cmd += ["--append-system-prompt", role.strip()]
        return cmd + (["--resume", session] if session else []) + [brief.strip()]
    if m["cli"] == "codex":
        cmd = ["codex", "exec", "-m", m["model"], "-c", f"model_reasoning_effort={m.get('effort', 'medium')}",
               "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--json", "-o", str(out)]
        return cmd + (["resume", session, brief.strip()] if session else [prompt])
    if m["cli"] == "agy":
        cmd = ["agy", "--model", m["model"], "--dangerously-skip-permissions", "--output-format", "json",
               "--print-timeout", "0"]
        if session:
            cmd += ["--conversation", session]
        return cmd + ["-p", brief.strip() if session else prompt]
    sys.exit(f"no runner for {m['cli']}")


def parse(cli: str, stdout: str, out: Path) -> tuple[str, str | None, str | None]:
    """Return (answer, session id, error)."""
    if cli == "claude":
        try:
            d = json.loads(stdout)
        except json.JSONDecodeError:
            return "", None, stdout[-400:] or "no output"
        return d.get("result", ""), d.get("session_id"), (d.get("result") if d.get("is_error") else None)
    if cli == "codex":
        sid = None
        for line in stdout.splitlines():
            if '"thread.started"' in line:
                try:
                    sid = json.loads(line).get("thread_id")
                except json.JSONDecodeError:
                    pass
        answer = out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""
        return answer, sid, None if answer.strip() else (stdout[-400:] or "no output")
    try:
        d = json.loads(stdout)
    except json.JSONDecodeError:
        return "", None, stdout[-400:] or "no output"
    err = None if d.get("status") == "SUCCESS" else str(d.get("error") or d.get("status"))
    return d.get("response", ""), d.get("conversation_id"), err


def remember(path: Path, key: str, sid: str) -> None:
    """Add one conversation id to the state file; safe when several workers run at once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as f:
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:  # Windows: no lock, last writer wins
            pass
        f.seek(0)
        text = f.read()
        data = json.loads(text) if text.strip() else {}
        data[key] = sid
        f.seek(0)
        f.truncate()
        f.write(json.dumps(data, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="model id from catalog.json")
    ap.add_argument("--role", type=Path, required=True, help="role instructions file")
    ap.add_argument("--brief", type=Path, required=True, help="the brief for this job")
    ap.add_argument("--cwd", type=Path, required=True, help="project folder the model works in")
    ap.add_argument("--key", help="conversation key, e.g. the task id; same key = continue")
    ap.add_argument("--state", type=Path, help="JSON file that remembers conversations per key")
    ap.add_argument("--timeout", type=int, default=3600)
    a = ap.parse_args()

    m = model_entry(a.model)
    state = {}
    if a.state and a.state.exists():
        state = json.loads(a.state.read_text(encoding="utf-8"))
    skey = f"{a.key}:{a.model}" if a.key else None
    session = state.get(skey) if skey else None

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "answer.txt"
        cmd = build(m, a.role.read_text(encoding="utf-8"), a.brief.read_text(encoding="utf-8"), session, out)
        try:
            r = subprocess.run(cmd, cwd=a.cwd, capture_output=True, text=True, timeout=a.timeout,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            print(f"ERROR: {a.model} timed out after {a.timeout}s", file=sys.stderr)
            sys.exit(1)
        answer, sid, err = parse(m["cli"], r.stdout, out)

    if sid and skey and a.state:
        remember(a.state, skey, sid)
    if err or r.returncode != 0 or not answer.strip():
        msg = (err or r.stderr or r.stdout or "no answer").strip()[-600:]
        print(("QUOTA: " if QUOTA.search(msg) else "ERROR: ") + msg, file=sys.stderr)
        sys.exit(3 if QUOTA.search(msg) else 1)
    print(answer.strip())


if __name__ == "__main__":
    main()
