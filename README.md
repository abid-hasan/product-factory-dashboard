# Product Factory Dashboard

A local web app that runs and shows the [Product Factory](https://github.com/abid-hasan/product-factory)
and [Idea Lab](https://github.com/abid-hasan/idea-lab) agent skills: idea → research → PRD → design and
stack → checkpoint → unattended build → release prep, all from Chrome instead of a terminal chat.

```bash
cd ~/workspace/my-new-app
product-factory-dashboard .
```

- Empty folder: the new-project wizard opens.
- Folder with `docs/product/`: the project opens where it stopped, with **Continue**.
- No folder: the list of all projects.

Other commands: `product-factory-dashboard status`, `stop` (after the current task), `stop --now`,
`stop --server`, `doctor`. `pfd` is a short alias.

## Install

```bash
pipx install git+https://github.com/abid-hasan/product-factory-dashboard.git
```

(or `pipx install -e <folder>` from a clone). Everything else ships inside: the Product Factory and
Idea Lab skills (`pfdash/skills/`, versions in `pfdash/skills/VERSIONS.json`), fonts, marked and
mermaid. No Python packages are needed beyond the standard library.

You need only:
- Python 3.9+
- at least one AI tool's CLI, installed and signed in: `claude`, `codex` or `agy`
- `git` (macOS asks to install the command line tools the first time; builds commit with it)
- optional: `gh` signed in, so each product gets a private GitHub repo (otherwise it stays local)

On the first start the dashboard checks which models this computer can use (one tiny call per
model, a few minutes); `product-factory-dashboard doctor` shows the result.

### Updating the bundled skills (maintainers)

After a new Product Factory or Idea Lab release, run `tools/sync_skills.sh` from this folder. It copies
each skill from its newest git tag, writes `VERSIONS.json`, and you test and commit. A skill developer
can point the dashboard at a working copy instead with `PFD_PF_SKILL` / `PFD_IL_SKILL` or the
`pf_skill` / `il_skill` settings; otherwise the bundled copy is always used.

## How it works

- **Server**: Python standard library only, on `127.0.0.1` (port 4317, or a free one). One server for all
  projects; it starts in the background, so closing the terminal or the tab does not stop it.
- **Engine (option ক)**: phases, the task loop, gates, git commit and push, and resume are plain code
  (`pfdash/engine/runner.py`). Models are called only for role work and for judgment steps (checkpoint
  check, routing a change request, "missed tap or real bug", fix tasks). Each project's engine is its own
  background process.
- **Roles** run through the bundled skill's own `tools/worker.py` on the model from `docs/product/models.json`
  (written with the skill's `tools/models.py`). The dashboard only switches Claude to `stream-json` so
  the live log can show commands and file edits. The engine reads the skill files as they are, so a
  skill update is one `tools/sync_skills.sh` away.
- **Source of truth**: `docs/product/` (STATE.md, TASKS.md, models.json…). `/product-factory resume`
  in a terminal works on the same project. Dashboard-only files live in `docs/product/.dashboard/`,
  which ignores itself in git.
- **Resume**: every phase and task stage is written to STATE.md and `.dashboard/events.jsonl` before and
  after it runs. After a closed terminal, a shutdown or a power cut, Continue follows Product Factory's
  resume rules: committed tasks are not redone, half-done work is stashed and the task restarts at the
  coder with its round count, agents' conversations continue from `.workers.json`, and agent processes
  left from the old run are ended.
- **One build at a time** across all folders (a lock in `~/.config/product-factory-dashboard/`);
  research and planning can run side by side. A Mac stays awake (`caffeinate`) during a build.

## Demo run

Tick "Demo run only" on the wizard's last step: every role answers with small fake files, so the whole
pipeline runs in seconds with no model calls. `PFD_DRY_DELAY=5` slows it down for watching.

## Files

```
pfdash/
  cli.py          the command
  server.py       JSON API, static files, live change stream (SSE)
  project.py      everything shown about a project, read from docs/product/
  state.py tasks.py   STATE.md and TASKS.md, read and edited in place
  models_api.py   model plan through the skill's models.py
  intake.py       wizard suggestions; IDEA.md, BRIEF.md and LOCAL.md
  engine/         runner.py (pipeline), agent.py (roles via worker.py), briefs.py, tools.py, dryrun.py
  static/         index.html, app.css, app.js, views.js, i18n.js (Bangla and English), fonts, marked, mermaid
```

Settings, presets and the project registry are in `~/.config/product-factory-dashboard/`.
