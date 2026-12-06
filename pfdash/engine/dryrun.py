"""Dry run: every role answers with small fake files, so the whole pipeline can be checked without model calls.

Start with `PFD_DRY_RUN=1` in the environment of the server (or engine). Nothing is pushed in a dry run.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .. import config

def _png(path: Path, w: int, h: int, rgb=(31, 90, 68)) -> None:
    """A plain coloured PNG, standard library only."""
    import struct
    import zlib
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


FEATURES = """# Features — dry run

| Rank | Id | Feature | What the user gets | Group | Priority | Free / Premium | Effort | Panel | Evidence |
|---|---|---|---|---|---|---|---|---|---|
| 1 | F01 | Quick add | Add an item in one tap | table stakes | must | free | S | 2.8 · 90 % | [link](https://example.com) |
| 2 | F02 | Lists | Group items into lists | table stakes | must | free | M | 2.6 · 80 % | [link](https://example.com) |
| 3 | F03 | Reminders | A notification at a set time | table stakes | must | free | M | 2.4 · 70 % | [link](https://example.com) |
| 4 | F04 | Themes | Pick colours | differentiator | could | Premium | S | 1.2 · 50 % | [link](https://example.com) |

## Suggested plans
| Plan | Price | Why (competitors) |
|---|---|---|
| Free | — | core use |
| Premium monthly | $2.99 | in line with others |
| Premium yearly | $19.99 | 45 % off |
| Premium lifetime | $49.99 | about 2.5× yearly |
"""


def fake_answer(root: Path, role: str, brief: str, key: str) -> str:
    root = Path(root)
    d = "docs/product"
    if role == "scout":
        area = key.rsplit("-", 1)[-1]
        return f"=== notes/{area}.md ===\n# {area} (dry run)\n- a note, read {time.strftime('%Y-%m-%d')} — [source](https://example.com)\n"
    if role == "analyst":
        if "REVIEW.md" in brief and "review mode" in brief:
            return "=== REVIEW.md ===\n# Review (dry run)\nThe research covers competitors; trends are missing.\n"
        if "SUMMARY.md" in brief:
            return f"=== FEATURES.md ===\n{FEATURES}\n=== REPORT.md ===\n# রিপোর্ট (dry run)\n\n- প্রথমে F01, F02, F03 বানাও।\n- প্যানেলের মূল দ্বিমত: F04।\n"
        feats = [{"id": f"F0{i}", "name": n, "group": g, "description": n} for i, (n, g) in
                 enumerate([("Quick add", "table stakes"), ("Lists", "table stakes"), ("Reminders", "table stakes"), ("Themes", "differentiator")], 1)]
        return f"=== FEATURES.md ===\n{FEATURES}\n=== panel/features.json ===\n{json.dumps(feats, indent=1)}\n=== panel/brief.md ===\nA to-do app (dry run).\n"
    if role == "pm":
        if "research yourself" in brief:
            config.write_text(root / d / "research/REPORT.md", "# Research (dry run)\n")
            return "done"
        config.write_text(root / d / "PRD.md", "# PRD — dry run\n\n## সারাংশ\n- অ্যাপটা কী: একটা ছোট টু-ডু অ্যাপ।\n\n## P0\n| ID | Feature | Priority |\n|---|---|---|\n| F01 | Quick add | P0 |\n| F02 | Lists | P0 |\n\n```mermaid\nflowchart LR\n  A[Quick add] --> B[Today] --> C[Reminder]\n```\n")
        return "PRD written: F01, F02 in P0."
    if role == "designer":
        if "Design-QA" in brief:
            return "1. Today screen — title uses 18 px, should be title-l (22 px) — nice"
        config.write_text(root / d / "DESIGN.md", "# Design — dry run\n\n## সারাংশ\nশান্ত, সবুজ।\n\n## Tokens\n| Token | Light | Dark |\n|---|---|---|\n| primary | #1F5A44 | #8FD1B2 |\n")
        config.write_text(root / d / "assets/icon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="10" fill="#1F5A44"/></svg>\n')
        for name, (w, h), dark in (("01-today", (390, 844), False), ("02-lists", (390, 844), False), ("03-today-dark", (390, 844), True)):
            _png(root / d / "design/mockups" / f"{name}.png", w, h, (24, 28, 26) if dark else (245, 242, 234))
            config.write_text(root / d / "design/mockups" / f"{name}.html", f"<html><body>{name}</body></html>\n")
        return "DESIGN.md, icon and 3 mockups written."
    if role == "architect":
        if "Skeleton mode" in brief:
            config.write_text(root / "README.md", "# Dry run app\n")
            config.write_text(root / "src/app.txt", "skeleton\n")
            config.write_text(root / d / "ARCHITECTURE.md", "# Architecture — dry run\n")
            tasks = ["# Tasks\n", "## P0\n"]
            for i, (title, size) in enumerate([("Quick add", "S"), ("Lists", "M"), ("Reminders", "M")], 1):
                tasks.append(f"### T0{i} — {title}\n- Status: todo\n- Size: {size}\n- Component: app\n- Depends on: {'-' if i == 1 else f'T0{i-1}'}\n- Feature: F0{i} (P0)\n- What: {title} for the user.\n- Acceptance:\n  - [ ] {title} works\n- QA platform: cli\n- QA steps:\n  1. `cat src/app.txt` → shows text\n- Files (hint): src/\n- Notes (filled by orchestrator):\n")
            tasks.append("## P1\n")
            tasks.append("### T04 — Themes\n- Status: todo\n- Size: S\n- Component: app\n- Depends on: -\n- Feature: F04 (P1)\n- What: Pick colours.\n- Acceptance:\n  - [ ] colours change\n- QA platform: cli\n- QA steps:\n  1. `true`\n- Notes (filled by orchestrator):\n")
            config.write_text(root / d / "TASKS.md", "\n".join(tasks))
            return "Skeleton done, 4 tasks."
        config.write_text(root / d / "STACK.md", """# Stack — dry run

## Summary (in the user's language — the user approves the stack from this)
- অংশ: একটা CLI অ্যাপ।

## Components

### app
- Platforms: cli
- Folder: .
- Language and framework: shell — why: dry run · alternative: none

| Step | Command | Notes |
|---|---|---|
| install | `true` | |
| lint / analyze | `test -d .` | zero errors |
| type check | `true` | |
| debug build — cli | `true` | artifact path: src/app.txt |
| run for QA | `cat src/app.txt` | |

## Tools this computer needs
| Tool | Version command | Status |
|---|---|---|
| git | `git --version` | |
""")
        return "STACK.md written: one cli component."
    if role in ("coder", "coder-light"):
        tid = key.split("-")[0]
        p = root / "src" / f"{tid}.txt"
        config.write_text(p, f"{tid} done {time.time()}\n")
        return f"Changed src/{tid}.txt"
    if role in ("reviewer", "reviewer-deep"):
        return "1. Acceptance: PASS (src)\n\nVERDICT: PASS\n\nMust-fix: none\n\nPolish:\n1. src — wording could be shorter"
    if role == "qa":
        return "Step 1: PASS\n\nTEST: PASS"
    if role == "release":
        config.write_text(root / "release/RELEASE.md", "# Release checklist — dry run 1.0.0\n\n## Command-line tool (cli)\n- [x] Package built: `release/builds/app.tar.gz`\n- [ ] README install steps\n- You: create the registry account → publish\n\n## Privacy policy\n- [ ] `release/privacy-policy.md`\n- You: put it on a public URL\n")
        return "RELEASE.md written."
    if role == "judge":
        if key.startswith("checkpoint"):
            return json.dumps({"consistent": True, "send_back_designer": False, "designer_problems": [],
                               "problems": {"bn": [], "en": []},
                               "bullets": {"bn": ["একটা ছোট টু-ডু অ্যাপ (dry run)", "P0: Quick add, Lists, Reminders", "ডিজাইন: শান্ত, সবুজ"],
                                           "en": ["A small to-do app (dry run)", "P0: Quick add, Lists, Reminders", "Design: calm, green"]},
                               "stack": {"bn": ["app: shell — dry run"], "en": ["app: shell — dry run"]},
                               "size": {"bn": "৩টা P0 আর ১টা P1 টাস্ক, প্রতিটা ~২০ মিনিট", "en": "3 P0 and 1 P1 tasks, ~20 min each"},
                               "next": {"bn": ["Approve দিলে স্কেলেটন, তারপর টাস্কগুলো একে একে"], "en": ["After approval: skeleton, then the tasks one by one"]}})
        if key.startswith("research-check"):
            return json.dumps({"ok": True, "problems": []})
        if key.startswith("change"):
            return json.dumps({"pm": "", "designer": "", "architect": "use the same stack, rename the component"})
        if key.startswith("qa-kind"):
            return json.dumps({"kind": "bug", "why": "dry run"})
        if key.startswith("fix-tasks"):
            return ""
        if key.startswith("report"):
            config.write_text(root / d / "REPORT.md", "# রিপোর্ট — dry run\n\nতোমার করা বাকি: রিলিজ চেকলিস্ট দেখো।\n")
            return "done"
    return "ok"
