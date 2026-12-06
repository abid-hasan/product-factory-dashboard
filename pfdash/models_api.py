"""The model plan, through the skill's own tools/models.py and catalog.json (never a copy)."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config

_mod_cache: dict[str, object] = {}
_refresh = {"running": False, "log": [], "started": None, "finished": None}

PRESET_BUILTIN = ("default", "cheap", "best")


def load(skill_dir: Path | None = None):
    skill_dir = skill_dir or config.pf_skill()
    if not skill_dir:
        raise RuntimeError("Product Factory skill not found")
    path = Path(skill_dir) / "tools" / "models.py"
    key = f"{path}:{path.stat().st_mtime}"
    if key not in _mod_cache:
        spec = importlib.util.spec_from_file_location(f"pf_models_{abs(hash(key))}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _mod_cache.clear()
        _mod_cache[key] = mod
    return _mod_cache[key]


def catalog() -> dict:
    m = load()
    cat = m.load_catalog()
    return {"models": cat["models"], "orchestrator": cat["orchestrator"], "updated": cat.get("updated", "")}


def available() -> dict:
    """Detection result from the skill's cache (cheap); never probes here."""
    m = load()
    data = config.read_json(m.CACHE, None)
    if data is None:
        data = {"checked": None, "clis": {c: bool(shutil.which(c)) for c in ("claude", "codex", "agy")}, "models": []}
    return data


def roles(skill: str = "product-factory") -> list[dict]:
    m = load()
    return [{"key": k, "label": label, "tier": tier, "rank": rank, "cheap": cheap}
            for k, label, tier, rank, cheap in m.ROLES[skill]]


def draft(skill: str = "product-factory", tool: str = "claude", fixed: dict | None = None) -> dict:
    m = load()
    found = available()
    fixed = {k: v for k, v in (fixed or {}).items() if v in found["models"]}
    plan = m.draft(skill, tool, found["models"], fixed)
    return plan


def default_choices(skill: str, tool: str) -> dict:
    m = load()
    return config.read_json(m.DEFAULTS / f"{skill}-{tool}.json", {}) or {}


def save_default(skill: str, tool: str, plan: dict) -> None:
    m = load()
    config.write_json(m.DEFAULTS / f"{skill}-{tool}.json", {k: r["model"] for k, r in plan["roles"].items()})


def write_plan(root: Path, plan: dict) -> None:
    """Write docs/product/MODELS.md and models.json the same way `models.py plan --out` does."""
    m = load()
    out = Path(root) / "docs/product"
    out.mkdir(parents=True, exist_ok=True)
    config.write_text(out / "MODELS.md", m.render(plan))
    config.write_json(out / "models.json", plan)


def orchestrators() -> list[dict]:
    """The orchestrator choices: the strongest model of each tool (the skill's rule), and whether it runs here."""
    cat = catalog()
    by_id = {m["id"]: m for m in cat["models"]}
    av = available()
    out = []
    for tool, mid in cat["orchestrator"].items():
        m = by_id.get(mid, {})
        installed = bool(av.get("clis", {}).get(tool)) or bool(shutil.which(tool))
        out.append({"tool": tool, "model": mid, "name": m.get("name", mid), "company": m.get("company", ""),
                    "aa": m.get("aa"), "installed": installed,
                    "available": mid in av.get("models", []) or (installed and not av.get("checked"))})
    return out


def default_tool() -> str:
    """The settings' tool when its CLI is here, else the first installed one."""
    want = config.load_settings().get("tool", "claude")
    have = [o["tool"] for o in orchestrators() if o["installed"] and o["available"]]
    return want if want in have or not have else have[0]


def set_orchestrator(plan: dict, tool: str) -> dict:
    cat = catalog()
    if tool not in cat["orchestrator"]:
        raise ValueError(f"unknown tool {tool}")
    plan["tool"] = tool
    plan["orchestrator"] = cat["orchestrator"][tool]
    return rerun_runs(plan)


def check(plan: dict) -> list[dict]:
    """The plan's rules, as warnings the UI shows next to the table."""
    by_id = {x["id"]: x for x in catalog()["models"]}
    avail = set(available()["models"])
    warn = []
    roles_ = plan.get("roles", {})
    coder = by_id.get(roles_.get("coder", {}).get("model"))
    for rk in ("reviewer", "reviewer-deep"):
        r = by_id.get(roles_.get(rk, {}).get("model"))
        if coder and r and r["company"] == coder["company"]:
            warn.append({"code": "same-company", "role": rk, "company": r["company"]})
    companies = {by_id[r["model"]]["company"] for r in roles_.values() if r.get("model") in by_id}
    orch = by_id.get(plan.get("orchestrator"))
    if orch:
        companies.add(orch["company"])
    if len(companies) == 1:
        warn.append({"code": "one-company", "company": next(iter(companies))})
    for k, r in roles_.items():
        if r.get("model") not in avail:
            warn.append({"code": "unavailable", "role": k, "model": r.get("model")})
    if plan.get("orchestrator") and avail and plan["orchestrator"] not in avail:
        warn.append({"code": "unavailable", "role": "orchestrator", "model": plan["orchestrator"]})
    return warn


def rerun_runs(plan: dict) -> dict:
    """Recompute the `runs` column for a plan after a role changed (dashboard runs every role via worker.py)."""
    by_id = {x["id"]: x for x in catalog()["models"]}
    for r in plan["roles"].values():
        mdl = by_id.get(r["model"])
        if mdl:
            r["runs"] = "native" if mdl["cli"] == plan.get("tool") and plan.get("tool") != "agy" else f"via {mdl['cli']} (tools/worker.py)"
    return plan


def preset_plan(name: str, skill: str, tool: str) -> dict:
    """default = the saved default (or the draft); cheap = cheapest per role; best = smartest per role."""
    if name == "default":
        return draft(skill, tool, default_choices(skill, tool))
    saved = (config.read_json(config.PRESETS, {}) or {}).get(name)
    if saved:
        return draft(skill, tool, saved.get("roles", {}))
    cat = {x["id"]: x for x in catalog()["models"]}
    avail = [cat[i] for i in available()["models"] if i in cat]
    base = draft(skill, tool, {})
    fixed = {}
    coder_co = None
    order = sorted(base["roles"].keys(), key=lambda k: k != "coder")
    for k in order:
        pool = list(avail)
        if k in ("reviewer", "reviewer-deep") and coder_co:
            pool = [x for x in pool if x["company"] != coder_co] or pool
        if not pool:
            continue
        if name == "cheap":
            tier_min = 58 if k in ("pm", "architect", "reviewer-deep") else 50
            pick = sorted([x for x in pool if x["aa"] >= tier_min] or pool, key=lambda x: (x["cost"], -x["aa"]))[0]
        else:
            pick = sorted(pool, key=lambda x: (-x["aa"], x["cost"]))[0]
        fixed[k] = pick["id"]
        if k == "coder":
            coder_co = pick["company"]
    plan = draft(skill, tool, fixed)
    for k in plan["roles"]:
        plan["roles"][k]["why"] = {"cheap": "cheapest that fits the role", "best": "highest AI index"}[name]
    return plan


def presets() -> dict:
    saved = config.read_json(config.PRESETS, {}) or {}
    return {"builtin": list(PRESET_BUILTIN), "saved": saved}


def save_preset(name: str, plan: dict) -> None:
    data = config.read_json(config.PRESETS, {}) or {}
    data[name] = {"roles": {k: r["model"] for k, r in plan["roles"].items()}, "saved": time.strftime("%Y-%m-%d %H:%M")}
    config.write_json(config.PRESETS, data)


# ---------------------------------------------------------------- detection refresh (slow: probes each model)

def refresh_status() -> dict:
    return dict(_refresh)


def first_run_check() -> bool:
    """On a new computer nothing has been detected yet: start the model check by itself."""
    try:
        if Path(load().CACHE).exists():
            return False
    except Exception:
        return False
    if not any(shutil.which(c) for c in ("claude", "codex", "agy")):
        return False
    return start_refresh()


def start_refresh() -> bool:
    if _refresh["running"]:
        return False
    skill = config.pf_skill()
    if not skill:
        return False

    def run():
        _refresh.update(running=True, log=[], started=time.strftime("%H:%M:%S"), finished=None)
        try:
            p = subprocess.Popen([sys.executable, str(skill / "tools" / "models.py"), "detect", "--refresh"],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL)
            for line in p.stdout:
                _refresh["log"].append(line.rstrip())
            p.wait()
        finally:
            _refresh.update(running=False, finished=time.strftime("%H:%M:%S"))

    threading.Thread(target=run, daemon=True).start()
    return True


def usage_by_company(root: Path) -> dict:
    from . import project
    return project.usage(root)["companies"]


def doctor() -> dict:
    """What this computer has: tools, models, skills, git and gh, Chrome."""
    av = available()
    pf = config.pf_skill()
    il = config.il_skill()

    def ver(cmd):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
            return (r.stdout or r.stderr).strip().splitlines()[0][:80] if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired, IndexError):
            return ""

    clis = {}
    for c in ("claude", "codex", "agy"):
        clis[c] = {"installed": bool(shutil.which(c)), "version": ver([c, "--version"]) if shutil.which(c) else ""}
    gh_user = ver(["gh", "api", "user", "--jq", ".login"]) if shutil.which("gh") else ""
    git_name = ver(["git", "config", "--global", "user.name"])
    chrome = Path("/Applications/Google Chrome.app").exists() or bool(shutil.which("google-chrome") or shutil.which("chromium"))
    try:
        cat_n = len(catalog()["models"])
    except Exception:
        cat_n = 0
    return {
        "clis": clis,
        "models": av.get("models", []),
        "models_checked": av.get("checked"),
        "catalog_models": cat_n,
        "skills": {
            "product-factory": {"path": str(pf) if pf else "", "version": config.skill_version(pf), "source": config.skill_source(pf)},
            "idea-lab": {"path": str(il) if il else "", "version": config.skill_version(il), "source": config.skill_source(il)},
        },
        "git": ver(["git", "--version"]) if shutil.which("git") else "",
        "gh": bool(shutil.which("gh")),
        "gh_user": gh_user,
        "git_identity": bool(git_name),
        "chrome": chrome,
        "python": sys.version.split()[0],
        "ok": bool(pf) and any(v["installed"] for v in clis.values()) and bool(av.get("models")) and bool(shutil.which("git")),
        "models_never_checked": not av.get("checked"),
    }
