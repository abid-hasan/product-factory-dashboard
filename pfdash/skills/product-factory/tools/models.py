#!/usr/bin/env python3
"""Find which AI models this computer can run, and draft a cross-company model plan per role.

    python3 models.py detect [--refresh]                       # what is available (cached 7 days)
    python3 models.py plan --skill product-factory --tool claude [--out docs/product]
    python3 models.py plan --skill idea-lab --tool agy --set coder=gpt-6.2-sol

The orchestrator is always the strongest model of the tool the session runs in. Every other role
gets the best available model for its job, ranked by catalog.json, with two rules: the reviewers
never share a company with the coder, and not every role comes from one company. Shared by
product-factory and idea-lab (keep both copies identical). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache" / "model-plan" / "available.json"
DEFAULTS = Path.home() / ".config" / "model-plan"
MAX_AGE = 7 * 24 * 3600

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# What each role needs. tier: frontier (aa >= 58), mid (50-57), light (below 50); an empty tier
# falls back to the next one up. rank: the metric that decides (cost = cheapest first);
# cheap: among near-equal models prefer the cheaper one, because the role uses many tokens.
ROLES = {
    "product-factory": [
        ("pm", "Product manager", "frontier", "aa", False),
        ("designer", "Designer", "frontier", "aa", False),
        ("architect", "Architect", "frontier", "coding", False),
        ("coder", "Coder (M, L tasks)", "frontier", "coding", True),
        ("coder-light", "Coder (S tasks)", "mid", "coding", True),
        ("reviewer", "Reviewer", "frontier", "aa", True),
        ("reviewer-deep", "Reviewer, large tasks", "frontier", "aa", False),
        ("qa", "QA tester", "mid", "tools", True),
        ("release", "Release", "mid", "cost", True),
        ("scout", "Research scout (Idea Lab)", "mid", "tools", True),
        ("analyst", "Research analyst (Idea Lab)", "frontier", "aa", False),
    ],
    "idea-lab": [
        ("scout", "Scout", "mid", "tools", True),
        ("analyst", "Analyst", "frontier", "aa", False),
    ],
}
TIERS = {"frontier": (58, 999), "mid": (50, 58), "light": (0, 50)}
UP = {"light": "mid", "mid": "frontier", "frontier": None}
NEAR = 3  # points: models this close on the deciding metric count as equal
REVIEWERS = {"reviewer", "reviewer-deep"}


def load_catalog() -> dict:
    return json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))


def probe(cli: str, model: str) -> bool:
    """One tiny call to see whether this account can use the model."""
    with tempfile.TemporaryDirectory() as tmp:
        if cli == "claude":
            cmd = ["claude", "-p", "--model", model, "Reply with OK"]
        elif cli == "codex":
            cmd = ["codex", "exec", "-m", model, "-c", "model_reasoning_effort=low",
                   "--skip-git-repo-check", "-s", "read-only", "-o", f"{tmp}/o.txt", "Reply with OK"]
        else:
            return False
        try:
            r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=180,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False
        out = r.stdout + (Path(f"{tmp}/o.txt").read_text() if Path(f"{tmp}/o.txt").exists() else "")
        return r.returncode == 0 and bool(out.strip())


def detect(refresh: bool = False) -> dict:
    if not refresh and CACHE.exists() and time.time() - CACHE.stat().st_mtime < MAX_AGE:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    cat = load_catalog()
    found = {"checked": time.strftime("%Y-%m-%d %H:%M"), "clis": {}, "models": []}
    for cli in ("claude", "codex", "agy"):
        found["clis"][cli] = bool(shutil.which(cli))
    agy_models = set()
    if found["clis"]["agy"]:
        try:
            r = subprocess.run(["agy", "models"], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL)
            agy_models = {line.split("\t")[0].strip() for line in r.stdout.splitlines() if "\t" in line}
        except subprocess.TimeoutExpired:
            pass
    for m in cat["models"]:
        if not found["clis"].get(m["cli"]):
            continue
        ok = m["model"] in agy_models if m["cli"] == "agy" else probe(m["cli"], m["model"])
        print(f"  {m['id']:28} {'available' if ok else 'not available'}", flush=True)
        if ok:
            found["models"].append(m["id"])
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(found, indent=2), encoding="utf-8")
    return found


def metric(m: dict, name: str) -> float:
    if name == "cost":
        return -m["cost"]
    v = m.get(name)
    return float(v) if v is not None else m["aa"] - 3  # unpublished: a little below its index


def candidates(cat: dict, available: list[str], tier: str | None) -> list[dict]:
    while tier:
        lo, hi = TIERS[tier]
        found = [m for m in cat["models"] if m["id"] in available and lo <= m["aa"] < hi]
        if found:
            return found
        tier = UP[tier]
    return []


def pick(cands: list[dict], rank: str, cheap: bool, avoid_company: str | None,
         spread_from: str | None) -> dict | None:
    cands = [m for m in cands if m["company"] != avoid_company] if avoid_company else cands
    if not cands:
        return None
    top = max(metric(m, rank) for m in cands)
    near = [m for m in cands if metric(m, rank) >= top - (0 if rank == "cost" else NEAR)]
    # among near-equal models: another company than the orchestrator's first (spreads the work
    # over several subscriptions), then cheaper for token-heavy roles or smarter for the rest
    return sorted(near, key=lambda m: (m.get("slow", False), m["company"] == spread_from,
                                       (m["cost"], -m["aa"]) if cheap else (-m["aa"], m["cost"])))[0]


def draft(skill: str, tool: str, available: list[str], fixed: dict[str, str]) -> dict:
    cat = load_catalog()
    by_id = {m["id"]: m for m in cat["models"]}
    orch_id = cat["orchestrator"][tool]
    orch = by_id[orch_id]
    plan = {"skill": skill, "tool": tool, "orchestrator": orch_id, "roles": {}}
    order = sorted(ROLES[skill], key=lambda r: r[0] not in ("coder", "scout"))  # coder first
    coder_company = None
    for key, label, tier, rank, cheap in order:
        if key in fixed:
            choice = by_id[fixed[key]]
            why = "your choice"
        else:
            avoid = coder_company if key in REVIEWERS else None
            choice = pick(candidates(cat, available, tier), rank, cheap, avoid, orch["company"])
            if choice is None:
                choice = pick(candidates(cat, available, "frontier"), rank, cheap, avoid, orch["company"]) \
                    or orch
            why = {"aa": "smartest", "coding": "best at agentic coding", "tools": "best at tool use",
                   "cost": "cheapest"}[rank] + f" {'for its tier' if tier != 'frontier' else 'available'}"
            if avoid:
                why += ", from another company than the coder"
        if key == "coder":
            coder_company = choice["company"]
        plan["roles"][key] = {"label": label, "model": choice["id"], "why": why}
    companies = {by_id[r["model"]]["company"] for r in plan["roles"].values()} | {orch["company"]}
    if len(companies) == 1:  # all one company: move the reviewer to the best other company
        other = [m for m in candidates(cat, available, "frontier") if m["company"] != orch["company"]]
        if other and "reviewer" in plan["roles"]:
            best = sorted(other, key=lambda m: -m["aa"])[0]
            plan["roles"]["reviewer"].update(model=best["id"], why="another company, so not every role is one company")
    for r in plan["roles"].values():
        m = by_id[r["model"]]
        r["runs"] = "native" if m["cli"] == tool and tool != "agy" else f"via {m['cli']} (tools/worker.py)"
    return plan


def render(plan: dict) -> str:
    by_id = {m["id"]: m for m in load_catalog()["models"]}
    o = by_id[plan["orchestrator"]]
    lines = [f"# Model plan — {plan['skill']}", "",
             f"Orchestrator: **{o['name']}** ({o['company']}) — this session; start it with this model.", "",
             "| Role | Model | Company | Runs | Why |", "|---|---|---|---|---|"]
    for key, r in plan["roles"].items():
        m = by_id[r["model"]]
        lines.append(f"| {r['label']} (`{key}`) | {m['name']} | {m['company']} | {r['runs']} | {r['why']} "
                     f"(AI index {m['aa']}) |")
    comp = sorted({by_id[r['model']]['company'] for r in plan['roles'].values()} | {o['company']})
    lines += ["", f"Companies used: {', '.join(comp)}."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("detect")
    d.add_argument("--refresh", action="store_true")
    p = sub.add_parser("plan")
    p.add_argument("--skill", choices=list(ROLES), required=True)
    p.add_argument("--tool", choices=["claude", "codex", "agy"], required=True)
    p.add_argument("--set", action="append", default=[], help="role=model-id, to override the draft")
    p.add_argument("--out", type=Path, help="folder to write MODELS.md and models.json into")
    p.add_argument("--save-default", action="store_true", help="remember these choices for next time")
    p.add_argument("--refresh", action="store_true")
    a = ap.parse_args()

    if a.cmd == "detect":
        found = detect(a.refresh)
        print(f"{len(found['models'])} models available (checked {found['checked']}): " + ", ".join(found["models"]))
        return
    found = detect(a.refresh)
    cat_ids = {m["id"] for m in load_catalog()["models"]}
    fixed = {}
    default_file = DEFAULTS / f"{a.skill}-{a.tool}.json"
    if default_file.exists():
        for k, v in json.loads(default_file.read_text(encoding="utf-8")).items():
            if v in found["models"]:
                fixed[k] = v
    for item in a.set:
        k, _, v = item.partition("=")
        if v not in cat_ids:
            sys.exit(f"unknown model {v}; choose from: {', '.join(sorted(cat_ids))}")
        if v not in found["models"]:
            sys.exit(f"{v} is not available on this computer (run: models.py detect --refresh)")
        fixed[k.strip()] = v
    plan = draft(a.skill, a.tool, found["models"], fixed)
    text = render(plan)
    print(text)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "MODELS.md").write_text(text, encoding="utf-8")
        (a.out / "models.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    if a.save_default:
        DEFAULTS.mkdir(parents=True, exist_ok=True)
        default_file.write_text(json.dumps({k: r["model"] for k, r in plan["roles"].items()}, indent=2),
                                encoding="utf-8")


if __name__ == "__main__":
    main()
