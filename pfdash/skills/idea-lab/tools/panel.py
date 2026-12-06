#!/usr/bin/env python3
"""Ask several AI models, each on its own, to vote on a product's feature list, then compare.

    python3 panel.py --dir <research>/panel            # needs brief.md and features.json there
    python3 panel.py --list                            # which models are available here
    python3 panel.py --dir ... --models id1,id2 --max 6 --timeout 600

Writes <dir>/<model>.json for each model, plus summary.json and SUMMARY.md. Exit code 2 when fewer
than 3 models answered. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCORE = {"must": 3, "should": 2, "could": 1, "skip": 0}
QUOTA = re.compile(r"quota|rate.?limit|usage limit|resource.?exhausted|429", re.I)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROMPT = """You are one member of a panel of independent product experts. Do not use tools, do not \
browse, do not ask questions. Answer from your own knowledge. Write every reason and view in
English, whatever language the brief or your other instructions use.

PRODUCT BRIEF
{brief}

CANDIDATE FEATURES (JSON)
{features}

TASK
1. Rate EVERY feature for a first version of this product: "must", "should", "could" or "skip".
   Give a reason of at most 15 words.
2. Name up to 5 important features that are missing from the list (name + why, at most 15 words).
3. Give your overall view in at most two sentences.

Reply with JSON only, no prose and no code fences, exactly in this shape:
{{"ratings": [{{"id": "F01", "verdict": "must", "why": "..."}}],
 "missing": [{{"name": "...", "why": "..."}}],
 "overall": "..."}}
"""


def load_models(path: Path) -> list[dict]:
    return [m for m in json.loads(path.read_text(encoding="utf-8"))["models"] if m.get("enabled", True)]


def available(models: list[dict]) -> list[dict]:
    return [m for m in models if shutil.which(m["cmd"][0])]


def extract_json(text: str) -> dict:
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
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
    raise ValueError("unfinished JSON object in the answer")


def ask(model: dict, prompt: str, timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "answer.txt"
        cmd = [a.replace("{prompt}", prompt).replace("{out}", str(out)) for a in model["cmd"]]
        try:
            r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=timeout,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"error": f"timed out after {timeout}s"}
        raw = r.stdout
        if model.get("parse") == "file":
            raw = out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""
        elif model.get("parse") == "agy-json":
            try:
                env = json.loads(r.stdout)
                if env.get("status") != "SUCCESS":
                    raw = ""
                    r = subprocess.CompletedProcess(r.args, 1, r.stdout, str(env.get("error", "")))
                else:
                    raw = env.get("response", "")
            except json.JSONDecodeError:
                raw = ""
        if r.returncode != 0 or not raw.strip():
            msg = (r.stderr or r.stdout or "no answer").strip()[-400:]
            return {"error": ("QUOTA: " if QUOTA.search(msg) else "") + msg}
        try:
            answer = extract_json(raw)
        except (ValueError, json.JSONDecodeError) as e:
            return {"error": f"unreadable answer: {e}", "raw": raw[-2000:]}
        return {"answer": answer}


def summarise(features: list[dict], results: dict[str, dict]) -> dict:
    ok = {m: r["answer"] for m, r in results.items() if "answer" in r}
    rows = []
    for f in features:
        votes = {}
        for m, a in ok.items():
            for rt in a.get("ratings", []):
                if str(rt.get("id")) == f["id"] and str(rt.get("verdict", "")).lower() in SCORE:
                    votes[m] = {"verdict": rt["verdict"].lower(), "why": rt.get("why", "")}
        verdicts = [v["verdict"] for v in votes.values()]
        scores = [SCORE[v] for v in verdicts]
        top = Counter(verdicts).most_common(1)
        rows.append({
            "id": f["id"], "name": f.get("name", ""), "group": f.get("group", ""),
            "votes": votes, "counts": dict(Counter(verdicts)),
            "score": round(sum(scores) / len(scores), 2) if scores else None,
            "consensus": top[0][0] if top else None,
            "agreement": round(top[0][1] / len(verdicts), 2) if top else None,
            "split": bool(scores) and max(scores) - min(scores) >= 2,
        })
    missing = Counter()
    reasons: dict[str, list] = {}
    for m, a in ok.items():
        for item in a.get("missing", [])[:5]:
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            key = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
            missing[key] += 1
            reasons.setdefault(key, []).append({"model": m, "name": name, "why": item.get("why", "")})
    return {
        "models_asked": list(results),
        "models_answered": list(ok),
        "errors": {m: r["error"] for m, r in results.items() if "error" in r},
        "features": sorted(rows, key=lambda r: (-(r["score"] or -1), r["id"])),
        "missing": [{"key": k, "count": c, "mentions": reasons[k]} for k, c in missing.most_common()],
        "overall": {m: a.get("overall", "") for m, a in ok.items()},
    }


def to_markdown(s: dict) -> str:
    n = len(s["models_answered"])
    out = [f"# Panel summary — {n} of {len(s['models_asked'])} models answered", "",
           "Models: " + ", ".join(s["models_answered"]), ""]
    if s["errors"]:
        out += ["Did not answer: " + "; ".join(f"{m} ({e[:80]})" for m, e in s["errors"].items()), ""]
    out += ["## Features, best first", "",
            "| Id | Feature | Score (0–3) | Consensus | Agreement | must / should / could / skip | Split |",
            "|---|---|---|---|---|---|---|"]
    for r in s["features"]:
        c = r["counts"]
        out.append(f"| {r['id']} | {r['name']} | {r['score']} | {r['consensus']} | "
                   f"{int((r['agreement'] or 0) * 100)} % | {c.get('must', 0)} / {c.get('should', 0)} / "
                   f"{c.get('could', 0)} / {c.get('skip', 0)} | {'yes' if r['split'] else ''} |")
    splits = [r for r in s["features"] if r["split"]]
    if splits:
        out += ["", "## Where models disagree", ""]
        for r in splits:
            out.append(f"- **{r['id']} {r['name']}**")
            for m, v in r["votes"].items():
                out.append(f"  - {m}: {v['verdict']} — {v['why']}")
    if s["missing"]:
        out += ["", "## Missing features the panel named", "", "| Named by | Feature | Why |", "|---|---|---|"]
        for item in s["missing"]:
            first = item["mentions"][0]
            out.append(f"| {item['count']} | {first['name']} | {first['why']} |")
    out += ["", "## Overall views", ""] + [f"- **{m}:** {v}" for m, v in s["overall"].items()]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, help="panel folder with brief.md and features.json")
    ap.add_argument("--models", help="comma-separated model ids (default: all available)")
    ap.add_argument("--max", type=int, default=10, help="most models to ask (default 10)")
    ap.add_argument("--timeout", type=int, default=600, help="seconds per model (default 600)")
    ap.add_argument("--parallel", type=int, default=5, help="models asked at once (default 5)")
    ap.add_argument("--config", type=Path, default=HERE / "models.json")
    ap.add_argument("--list", action="store_true", help="list available models and exit")
    args = ap.parse_args()

    models = available(load_models(args.config))
    if args.models:
        wanted = [x.strip() for x in args.models.split(",")]
        models = [m for m in models if m["id"] in wanted]
    models = models[: args.max]
    if args.list:
        for m in models:
            print(f"{m['id']:28} {m.get('company', '')}")
        print(f"{len(models)} available")
        return
    if not args.dir:
        ap.error("--dir is required")
    brief = (args.dir / "brief.md").read_text(encoding="utf-8")
    features = json.loads((args.dir / "features.json").read_text(encoding="utf-8"))
    prompt = PROMPT.format(brief=brief.strip(), features=json.dumps(features, ensure_ascii=False))

    print(f"Asking {len(models)} models: " + ", ".join(m["id"] for m in models), flush=True)
    with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
        futures = {m["id"]: pool.submit(ask, m, prompt, args.timeout) for m in models}
        results = {}
        for mid, fut in futures.items():
            results[mid] = fut.result()
            (args.dir / f"{mid}.json").write_text(json.dumps(results[mid], ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
            print(f"  {mid}: {'ok' if 'answer' in results[mid] else results[mid]['error'][:120]}", flush=True)

    summary = summarise(features, results)
    (args.dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.dir / "SUMMARY.md").write_text(to_markdown(summary), encoding="utf-8")
    n = len(summary["models_answered"])
    print(f"{n} of {len(models)} models answered → {args.dir / 'SUMMARY.md'}")
    if n < 3:
        sys.exit(2)


if __name__ == "__main__":
    main()
