"""The briefs the engine sends each role, following SKILL.md "Briefing subagents" and Idea Lab's steps."""
from __future__ import annotations

import time
from pathlib import Path

LANG = {"bn": "Bangla", "en": "English"}

DOCS = "docs/product"


def lang_name(code: str) -> str:
    return LANG.get(code, code)


def _existing(root: Path, *rels: str) -> str:
    return "\n".join(f"- {r}" for r in rels if (Path(root) / r).exists())


def common_reads(root: Path) -> str:
    return _existing(root, f"{DOCS}/IDEA.md", f"{DOCS}/research/REPORT.md", f"{DOCS}/research/FEATURES.md",
                     f"{DOCS}/research/USER-CHOICES.md", f"{DOCS}/PRD.md", f"{DOCS}/DESIGN.md", f"{DOCS}/STACK.md",
                     f"{DOCS}/ARCHITECTURE.md")


def comments_block(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["", "## The user's comments to address (written in the dashboard)"]
    for c in items:
        lines.append(f"- On `{c['path']}`" + (f" (about: \"{c['quote'][:160]}\")" if c.get("quote") else "") + f": {c['text']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- Idea Lab (embedded)

SCOUT_AREAS = {
    "competitors": ("notes/competitors.md",
                    "The 6–10 leading products (store charts, \"best X apps\" lists, Product Hunt, official sites), each "
                    "with platforms, price and plans, and a feature matrix (rows features, columns products: has / partial / "
                    "no). Include new products from the last 12 months."),
    "users": ("notes/users.md",
              "What users love and hate, from app store reviews, Reddit, forums and YouTube comments, as short quotes "
              "with links. Find complaints that repeat across products — those are openings."),
    "trends": ("notes/trends.md",
               "What is changing now. Market: growth, new entrants, pricing moves, funding news. Product: features "
               "spreading across apps (AI, widgets, sync, privacy). Social: what people post and ask about on Reddit, "
               "YouTube, TikTok and X. Each trend with a source and a date, and whether it is rising, peak or fading."),
}


def scout(root: Path, area: str, out_dir: str, lang: str) -> str:
    rel, what = SCOUT_AREAS[area]
    return f"""You are a scout for Idea Lab, run in embedded mode by Product Factory. Ask the user nothing.

Read: {out_dir}/BRIEF.md
Your area: **{area}**. {what}
Today's date: {time.strftime('%Y-%m-%d')}. Note the date you read each source.

Return your notes in your final answer as one file, under this exact line:
=== {rel} ===
Short, dated notes with source links; English. Never copy competitors' names into product ideas, text or look.
"""


def analyst_features(root: Path, out_dir: str, il_skill: Path, lang: str, review: bool) -> str:
    src = f"- {out_dir}/REVIEW.md and everything in {out_dir}/given/ (the user's own research)\n" if review else ""
    return f"""You are the analyst for Idea Lab, run in embedded mode by Product Factory. Ask the user nothing.

Read:
- {out_dir}/BRIEF.md
{src}- the scouts' notes in {out_dir}/notes/ (those that exist)
- the template {il_skill}/templates/FEATURES.md and {il_skill}/references/panel.md

Return, each under its own `=== <path> ===` line (paths relative to {out_dir}):
=== FEATURES.md ===
20–40 features, each with an id, a one-line description, a group (table stakes / differentiator / trend bet /
skip), evidence links, effort (S/M/L), a free or Premium suggestion and your own priority (must / should /
could / skip). Ranked, best first.
=== panel/features.json ===
=== panel/brief.md ===
as references/panel.md describes. features.json must parse as JSON.
"""


def analyst_review(root: Path, out_dir: str, lang: str) -> str:
    return f"""You are the analyst for Idea Lab in review mode, embedded in Product Factory. Ask the user nothing.

The user brought their own research: read everything in {out_dir}/given/ and {out_dir}/BRIEF.md.
Return, under the line `=== REVIEW.md ===`, a short review in {lang_name(lang)}: what the research covers
well, what is missing or stale (no competitors from the last year, no user voice, no trends, claims without
sources), and which gaps matter for deciding features.
"""


def analyst_report(root: Path, out_dir: str, il_skill: Path, lang: str) -> str:
    return f"""Continue as the Idea Lab analyst. The model panel has voted: read {out_dir}/panel/SUMMARY.md.

Return, each under its own `=== <path> ===` line (relative to {out_dir}):
=== FEATURES.md ===
updated: add the panel's votes and agreement to each feature; move features the panel strongly disagrees
with and say why; add missing features that two or more models named, marked "(panel)" — "from the panel,
needs checking".
=== REPORT.md ===
from the template {il_skill}/templates/REPORT.md, in {lang_name(lang)}, plain and casual, the way a colleague
explains it. Every competitor and trend has a source and a date. Include a generous recommended feature list
and the panel's main disagreement.
"""


def analyst_fix(problems: list[str]) -> str:
    return "The orchestrator checked your report and found these problems. Fix them and return the changed files the same way:\n" + \
        "\n".join(f"- {p}" for p in problems)


# ---------------------------------------------------------------- Product Factory, half 1

def pm_research(root: Path, pf: Path, lang: str) -> str:
    return f"""Idea Lab is not installed, so you do the research yourself (your role file says how).

Read: {DOCS}/IDEA.md
Write: {DOCS}/research/REPORT.md with competitors, user complaints and a ranked feature list. Summary in {lang_name(lang)}.
If you may not write files, return the file under `=== {DOCS}/research/REPORT.md ===` instead.
"""


def pm_prd(root: Path, pf: Path, lang: str, comments: str = "") -> str:
    return f"""Write the PRD.

Read:
{common_reads(root)}

Template: {pf}/templates/PRD.md
Write: {DOCS}/PRD.md — P0 (must ship in this run), P1 (if time), P2 (later), stories with acceptance criteria,
non-goals. P0 must fit one run: about 12 tasks per component, fewer with a short time budget (IDEA.md).
Follow the user's choices in research/USER-CHOICES.md when it exists. The summary at the top is in {lang_name(lang)}.
If you may not write files, return the file under `=== {DOCS}/PRD.md ===` instead.
{comments}"""


def designer(root: Path, pf: Path, lang: str, comments: str = "") -> str:
    return f"""Design mode.

Read:
{common_reads(root)}

Template: {pf}/templates/DESIGN.md
Write: {DOCS}/DESIGN.md, the icon at {DOCS}/assets/icon.svg, and mockups of the 4–6 key screens in
{DOCS}/design/mockups/ (HTML rendered to PNG with headless Chrome, as your role file says). The summary at the
top of DESIGN.md is in {lang_name(lang)}. "Done" means DESIGN.md, icon.svg and one PNG per mockup exist and agree.
{comments}"""


def designer_fix(problems: list[str]) -> str:
    return "The orchestrator looked at the mockups and found these problems. Fix them in the mockups (and DESIGN.md if needed), render the PNGs again, and report:\n" + \
        "\n".join(f"- {p}" for p in problems)


def architect_stack(root: Path, pf: Path, lang: str, comments: str = "") -> str:
    return f"""Stack mode.

Read:
{common_reads(root)}
- {pf}/references/surfaces.md

Template: {pf}/templates/STACK.md
Write: {DOCS}/STACK.md — components, the proposed stack for each with reasons and one alternative, folder
layout, every command (exact and non-interactive, in the commands table), the tools this computer needs, and
any account or hosted service the user must create later. The summary at the top is in {lang_name(lang)}.
Do not create any project files in this mode.
{comments}"""


def change_request(text: str, what: str) -> str:
    return f"""The user looked at the checkpoint and asked for a change. Apply it to {what}, keep everything else as it is, and report what changed.

The user's words: {text}
"""


# ---------------------------------------------------------------- half 2

def architect_skeleton(root: Path, pf: Path, lang: str, comments: str = "") -> str:
    return f"""Skeleton mode. The user approved the PRD, design and stack.

Read:
{common_reads(root)}
- the mockups in {DOCS}/design/mockups/ (when the product has a UI)

Template for the build plan: {pf}/templates/TASKS.md
Create every component, the theme from DESIGN.md tokens, the app shell with its real name and icon, strict lint
and type-check config, .gitignore, AGENTS.md and CLAUDE.md, {DOCS}/ARCHITECTURE.md and {DOCS}/TASKS.md, as your
role file says. Run each component's install and gates from STACK.md until zero errors and the debug builds pass.
Do not commit. Summaries for the user are in {lang_name(lang)}.
{comments}"""


def gate_fix(error: str) -> str:
    return f"""The gates failed after your work. Fix the cause (not the gate), run the gate again, and report.

{error[-5000:]}
"""


def coder(root: Path, task: dict, comp: dict | None, stack_section: str, lang: str, comments: str = "") -> str:
    mock = Path(root) / DOCS / "design/mockups"
    mocks = "\n".join(f"- {p.relative_to(root).as_posix()}" for p in sorted(mock.glob("*.png"))) if mock.is_dir() else ""
    return f"""Implement exactly one task. Component: {task.get('component') or (comp or {}).get('name', '-')}.

## The task (verbatim from {DOCS}/TASKS.md)
{task['raw']}

## Read first
- AGENTS.md or CLAUDE.md (project rules)
- {DOCS}/ARCHITECTURE.md
- {DOCS}/DESIGN.md — the sections this task touches
{mocks and "- the mockups of the screens it builds:" + chr(10) + mocks}

## The component's STACK.md section
{stack_section}

Run only the component's lint and type-check gates; never build for a device or run the product.
{comments}"""


def coder_fix(items: str) -> str:
    return f"""Fix list for the same task (round after review / QA / gates). Fix every item and say per item what you changed.

{items}
"""


def reviewer(root: Path, task: dict) -> str:
    return f"""Review this task's change. You did not write it.

## The task
{task['raw']}

## Read
- {DOCS}/PRD.md, {DOCS}/DESIGN.md, {DOCS}/STACK.md, {DOCS}/ARCHITECTURE.md

## See the change
- `git diff HEAD -- . ':(exclude)docs/product'`
- new files: `git ls-files -o --exclude-standard -- . ':(exclude)docs/product'`

Run only the lint and type-check gates from STACK.md, never a build. End with VERDICT: PASS or VERDICT: FAIL.
"""


def qa(root: Path, pf: Path, task: dict, platform: str, artifact: str) -> str:
    return f"""Test task {task['id']} by running the product.

## QA steps (from {DOCS}/TASKS.md)
{task['fields'].get('QA steps', task['raw'])}

- Platform: {platform}
- Debug build (already made, do not build again): {artifact or 'see the run command in STACK.md'}
- Rules and drivers: {pf}/references/surfaces.md
- Default language, light mode. Evidence goes to {DOCS}/qa/{task['id']}/.

End with TEST: PASS or TEST: FAIL and, for each failure: platform, step, expected, what you saw, evidence path.
"""


def qa_regression(root: Path, pf: Path, n: int, platforms: list[str], langs: list[str]) -> str:
    extra = next((x for x in langs[1:] if x in ("ar", "ur", "fa", "he")), langs[1] if len(langs) > 1 else "")
    return f"""Regression pass {n}. Run the main flows of the product built so far on every interactive platform
({', '.join(platforms)}), in the default language, {('in ' + extra + ' and ') if extra else ''}in dark mode, plus a launch
smoke test on each other platform. Debug builds were made just now (paths in {DOCS}/STACK.md).

- Read {DOCS}/PRD.md (P0 stories) and {DOCS}/TASKS.md (done tasks) to know the main flows.
- Rules and drivers: {pf}/references/surfaces.md
- Evidence goes to {DOCS}/qa/regression-{n}/.

End with TEST: PASS or TEST: FAIL and, for each failure: platform, step, expected, what you saw, evidence path.
"""


def designer_qa(root: Path) -> str:
    return f"""Design-QA mode. Compare the built product's screenshots with the design.

Read {DOCS}/DESIGN.md, the mockups in {DOCS}/design/mockups/ and the screenshots in {DOCS}/qa/.
Return a numbered list: screen, what is wrong, what it should be (token names), severity (must-fix / nice).
Only real mismatches. Never edit files.
"""


def release(root: Path, pf: Path, lang: str) -> str:
    return f"""Release prep.

Read:
{common_reads(root)}
- {pf}/references/release.md
- {pf}/references/surfaces.md

Do everything release.md says; RELEASE.md's summary for the user is in {lang_name(lang)}. Never upload, deploy,
create signing keys or accounts, or commit.
"""


# ---------------------------------------------------------------- orchestrator (judge)

def judge_checkpoint(root: Path, lang: str, missing_tools: list[str], owner: str) -> str:
    mock = Path(root) / DOCS / "design/mockups"
    pngs = "\n".join(f"- {p.relative_to(root).as_posix()}" for p in sorted(mock.glob("*.png"))) if mock.is_dir() else "- (no mockups: the product has no UI)"
    return f"""Checkpoint. Read {DOCS}/IDEA.md, {DOCS}/PRD.md, {DOCS}/DESIGN.md (if any) and {DOCS}/STACK.md, and look at each mockup:
{pngs}

Check that PRD, DESIGN and STACK agree: every P0 screen designed, nothing designed that is not in the PRD,
every platform covered by a component. Look at each mockup PNG; is any broken or clearly off (cut-off text,
wrong colours, empty page)?

Reply with JSON only:
{{"consistent": true|false,
 "send_back_designer": true|false,
 "designer_problems": ["<what to fix in the mockups, English>"],
 "problems": {{"bn": ["..."], "en": ["..."]}},
 "bullets": {{"bn": ["5–8 bullets: what the product will be, the P0 list, the design direction in one line"], "en": [...]}},
 "stack": {{"bn": ["one line per component: what, why, the alternative"], "en": [...]}},
 "size": {{"bn": "number of P0 and P1 tasks the architect expects, about 20–30 min each, and what to cut if too long", "en": "..."}},
 "next": {{"bn": ["what happens next and what the user finds when it is done"], "en": [...]}}}}
Tools missing on this computer: {', '.join(missing_tools) or 'none'}. GitHub owner: {owner or 'unknown'}.
"""


def judge_report_check(out_dir: str) -> str:
    return f"""Check the research report: {out_dir}/REPORT.md and {out_dir}/FEATURES.md. Every competitor and trend has a
source and a date, the top features follow from the evidence and the panel, nothing is copied from a competitor,
and the language is plain. Reply with JSON only: {{"ok": true|false, "problems": ["..."]}}
"""


def judge_change(text: str, has_designer: bool) -> str:
    return f"""At the checkpoint the user asked for this change: "{text}"
Which documents must change? Reply with JSON only:
{{"pm": "<what to change in PRD.md, or empty>", "designer": "<what to change in DESIGN.md and the mockups, or empty>",
 "architect": "<what to change in STACK.md, or empty>"}}
{'' if has_designer else 'This product has no UI, so leave designer empty.'}
"""


def judge_qa_kind(report: str) -> str:
    return f"""A QA run failed. Decide whether the failure is a real product bug, or only QA missing a tap or click
(it picked the wrong element, timing). Reply with JSON only: {{"kind": "bug" | "missed-interaction", "why": "..."}}

QA report:
{report[-6000:]}
"""


def judge_fix_tasks(source: str, report: str, start_id: str, component_names: list[str]) -> str:
    return f"""Turn the must-fix problems from this {source} into S-size fix tasks for {DOCS}/TASKS.md, in the same
format as the tasks already there (read the file). Use ids {start_id}, {start_id}b, {start_id}c … Each task: Status todo,
Size S, one Component from: {', '.join(component_names) or 'the only component'}, Depends on -, What, Acceptance,
QA platform, QA steps. Only must-fix items; return an empty reply if there are none.

Reply with the markdown task blocks only (### headings), nothing else.

{source} report:
{report[-8000:]}
"""


def judge_report(root: Path, pf: Path, lang: str) -> str:
    return f"""The run is finished. Fill {pf}/templates/REPORT.md into {DOCS}/REPORT.md, in {lang_name(lang)}, plain and casual.
Lead with what the user must do next. Read {DOCS}/STATE.md, {DOCS}/TASKS.md, {DOCS}/DECISIONS.md, {DOCS}/POLISH.md,
release/RELEASE.md and `git log --oneline`. Write that one file and nothing else, then reply "done".
"""
