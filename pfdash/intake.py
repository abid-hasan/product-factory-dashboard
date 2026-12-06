"""The new-project wizard: suggestions from the idea, and IDEA.md / BRIEF.md written from the answers."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import config

PLATFORM_HINTS = {
    "android": r"phone|mobile|app\b|অ্যাপ|ফোন|মোবাইল|android",
    "ios": r"phone|mobile|iphone|ios|app\b|অ্যাপ|ফোন|মোবাইল",
    "web": r"web|dashboard|team|saas|browser|ওয়েব|ড্যাশবোর্ড|টিম",
    "api": r"sync|account|team|server|backend|login|সিঙ্ক|অ্যাকাউন্ট|সার্ভার",
    "cli": r"\bcli\b|command|terminal|converter|কমান্ড|টার্মিনাল",
    "macos": r"desktop|mac\b|macos|ডেস্কটপ",
    "windows": r"desktop|windows|ডেস্কটপ",
    "linux": r"linux",
}

SUGGEST_PROMPT = """You help start a new software product. Read the idea and answer with ONLY a JSON object, no prose:
{{"name": "<short product name, in English letters>",
 "pitch": "<one line, in {lang_name}>",
 "users": "<target users, one line, in {lang_name}>",
 "platforms": {{"android": [true|false, "<one-line reason in {lang_name}>"], "ios": [...], "macos": [...],
   "windows": [...], "linux": [...], "web": [...], "api": [...], "cli": [...]}},
 "data": "device" | "server",
 "revenue": {{"model": "subscription" | "paid" | "ads" | "free", "monthly": true, "yearly": true, "lifetime": true,
   "reason": "<one line in {lang_name}>"}},
 "languages": ["<ISO codes, the product's likely languages, first is the main one>"]}}
Suggest a subscription (free tier + Premium monthly, yearly and lifetime) unless the idea clearly needs
something else. Pick platforms the idea really needs; a note app with sync needs an api.

IDEA: {idea}
"""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "app"


def heuristic(idea: str) -> dict:
    low = idea.lower()
    plats = {p: [bool(re.search(rx, low)), ""] for p, rx in PLATFORM_HINTS.items()}
    if not any(v[0] for v in plats.values()):
        plats["android"][0] = plats["ios"][0] = True
    words = re.findall(r"[A-Za-z][A-Za-z0-9]+", idea)
    name = " ".join(w.capitalize() for w in words[:2]) or "New App"
    return {"name": name, "pitch": "", "users": "", "platforms": plats,
            "data": "server" if plats["api"][0] else "device",
            "revenue": {"model": "subscription", "monthly": True, "yearly": True, "lifetime": True, "reason": ""},
            "languages": ["bn", "en"] if re.search(r"[ঀ-৿]", idea) else ["en"], "source": "heuristic"}


# a quick, cheap model per tool for the wizard's suggestion (one short call, no tools)
SUGGEST_MODEL = {"claude": "claude-sonnet-5-5", "codex": "gpt-6.2-sol", "agy": "gemini-4-neon-medium"}


def _ask(tool: str, model: str, prompt: str, tmp: str, timeout: int) -> str:
    """One plain question to a tool's CLI; returns the text answer."""
    if tool == "claude":
        r = subprocess.run(["claude", "-p", "--model", model, "--output-format", "json", prompt],
                           capture_output=True, text=True, timeout=timeout, cwd=tmp, stdin=subprocess.DEVNULL)
        return json.loads(r.stdout).get("result", "")
    if tool == "codex":
        out = Path(tmp) / "answer.txt"
        subprocess.run(["codex", "exec", "-m", model, "-c", "model_reasoning_effort=low", "--skip-git-repo-check",
                        "-s", "read-only", "-o", str(out), prompt],
                       capture_output=True, text=True, timeout=timeout, cwd=tmp, stdin=subprocess.DEVNULL)
        return out.read_text(encoding="utf-8") if out.exists() else ""
    r = subprocess.run(["agy", "--model", model, "--output-format", "json", "-p", prompt],
                       capture_output=True, text=True, timeout=timeout, cwd=tmp, stdin=subprocess.DEVNULL)
    return json.loads(r.stdout).get("response", "")


def suggest(idea: str, lang: str = "bn", timeout: int = 120, tool: str | None = None) -> dict:
    """Ask a quick model for the wizard's pre-ticked answers, on the dashboard's tool (the orchestrator's,
    or the first one installed); fall back to keywords if no tool answers."""
    from . import models_api
    try:
        first = tool or models_api.default_tool()
        cat = {m["id"]: m for m in models_api.catalog()["models"]}
    except Exception:
        first, cat = tool or "claude", {}
    order = [first] + [t for t in ("claude", "codex", "agy") if t != first]
    prompt = SUGGEST_PROMPT.format(idea=idea.strip()[:4000], lang_name="Bangla" if lang == "bn" else "English")
    for t in order:
        if not shutil.which(t):
            continue
        mid = SUGGEST_MODEL[t]
        model = (cat.get(mid) or {}).get("model", mid)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = _ask(t, model, prompt, tmp, timeout)
            data = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
        except Exception:
            continue
        base = heuristic(idea)
        base.update({k: v for k, v in data.items() if v})
        base["source"] = f"{t}:{mid}"
        return base
    return heuristic(idea)


def detect_accounts() -> dict:
    def run(cmd):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
            return r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""
    import platform as _pf
    return {
        "gh_owner": run(["gh", "api", "user", "--jq", ".login"]) if shutil.which("gh") else "",
        "git_name": run(["git", "config", "user.name"]),
        "git_email_set": bool(run(["git", "config", "user.email"])),
        "os": {"Darwin": "macOS", "Linux": "Linux", "Windows": "Windows"}.get(_pf.system(), _pf.system()),
    }


LANG_NAMES = {"bn": "Bangla", "en": "English", "ar": "Arabic", "ur": "Urdu", "hi": "Hindi", "id": "Indonesian",
              "ms": "Malay", "tr": "Turkish", "fr": "French", "es": "Spanish", "de": "German", "zh": "Chinese"}


def revenue_text(rev: dict) -> str:
    model = (rev or {}).get("model", "subscription")
    if model == "subscription":
        plans = [p for p in ("monthly", "yearly", "lifetime") if rev.get(p)]
        return f"subscription (free tier + Premium: {' / '.join(plans) or 'monthly / yearly'})"
    return model


def render_idea(it: dict, acc: dict) -> str:
    plats = it.get("platforms") or []
    reasons = it.get("platform_reasons") or {}
    langs = it.get("languages") or []
    lang_line = ", ".join(f"{LANG_NAMES.get(c, c)} ({c})" for c in langs) or "English (en)"
    store = any(p in plats for p in ("android", "ios", "macos", "windows"))
    owner = acc.get("gh_owner") or "<owner>"
    repo = it.get("repo") or slug(it.get("name", "app"))
    pkg = it.get("package") or (f"com.{re.sub(r'[^a-z0-9]', '', owner.lower())}.{re.sub(r'[^a-z0-9]', '', repo.lower())}" if store else "n/a")
    budget = it.get("time_budget") or "none"
    must = it.get("must_have") or "-"
    mustnot = it.get("must_not") or "-"
    return f"""# Idea

## In the user's words
> {it.get('idea', '').strip()}

## Product
- Product name: {it.get('name', '')}
- Repo name: {repo}
- Package / bundle id: {pkg}
- One-line pitch: {it.get('pitch', '')}
- Target users: {it.get('users', '')}
- Must have: {must}
- Must NOT have: {mustnot}
- Monetisation: {revenue_text(it.get('revenue') or {})}
  - Premium includes: <filled by the PM>

## Technical
- Platforms: {', '.join(plats)}
  - Why each: {'; '.join(f'{p}: {reasons.get(p, "")}' for p in plats if reasons.get(p))}
- Data: {'on a server with accounts (adds an `api` component)' if it.get('data') == 'server' else 'on the device only'}
- Stack wishes: {it.get('stack_wish') or 'none — architect proposes'}
- Languages: {lang_line}
- Android upload keystore: {'none' if 'android' in plats else 'n/a'}

## Run
- Time budget: {budget}, counted from approval
- Tool: Product Factory Dashboard (orchestrator: {it.get('orchestrator', 'claude')})

## Accounts (detected at intake)
- GitHub owner: {owner} → repo: {owner}/{repo} (private)
- Store or hosting accounts the user has: unknown

Machine details (paths, devices, keystore) are in `docs/product/LOCAL.md`, which is not committed.
"""


def render_brief(it: dict, user_lang: str) -> str:
    return f"""# Brief

- Idea: {it.get('idea', '').strip()}
- Product name: {it.get('name', '')}
- Who it is for and where: {it.get('users') or 'see the idea'}
- Platforms: {', '.join(it.get('platforms', []))}
- Known competitors or apps the user likes: {it.get('competitors') or 'none named'}
- How it should earn: {revenue_text(it.get('revenue') or {})}
- Languages of the product: {', '.join(it.get('languages', []))}
- Report language (the user's language): {LANG_NAMES.get(user_lang, user_lang)}
- Date: {time.strftime('%Y-%m-%d')}
"""


def render_local(plats: list[str], acc: dict) -> str:
    """Detect the targets the platforms need, like the skill's intake step does."""
    import os

    def run(cmd, timeout=30):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            return r.stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    sdk = ""
    avd = ""
    if "android" in plats:
        for c in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), str(Path.home() / "Library/Android/sdk"), str(Path.home() / "Android/Sdk")):
            if c and Path(c).is_dir():
                sdk = c
                break
        if sdk:
            avd = (run([f"{sdk}/emulator/emulator", "-list-avds"]).split() or [""])[0]
    sim = ""
    if "ios" in plats and shutil.which("xcrun"):
        out = run(["xcrun", "simctl", "list", "devices", "available"])
        names = re.findall(r"^\s+(iPhone[^(]+?)\s+\(", out, re.M)
        sim = names[-1].strip() if names else ""
    chrome = "Chrome" if Path("/Applications/Google Chrome.app").exists() else ("Chromium" if shutil.which("chromium") else "missing")
    docker = ("installed" if shutil.which("docker") else "missing") if "api" in plats else "n/a"
    return f"""# This computer (not committed — listed in .gitignore)

- Operating system: {acc.get('os', '')}
- git identity set: {'yes' if acc.get('git_name') and acc.get('git_email_set') else 'no'}
- Android SDK: {sdk or ('missing' if 'android' in plats else 'n/a')}
- Android SDK licences accepted: {'unknown' if 'android' in plats else 'n/a'}
- Android emulator AVD: {avd or ('missing' if 'android' in plats else 'n/a')}
- Android emulator serial: -
- iOS simulator: {sim or ('missing' if 'ios' in plats else 'n/a')}
- Xcode licence and CocoaPods: {'unknown' if any(p in plats for p in ('ios', 'macos')) else 'n/a'}
- Browser for web QA: {chrome if 'web' in plats else 'n/a'}
- Docker: {docker}
- Android upload keystore path: none
"""
