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
pipx install -e ~/workspace/product-factory-dashboard
```

Needs Python 3.9+, the Product Factory skill (Idea Lab is optional), and at least one signed-in tool:
`claude`, `codex` or `agy`. No other dependencies. macOS and Chrome for v1.

## How it works

- **Server**: Python standard library only, on `127.0.0.1` (port 4317, or a free one). One server for all
  projects; it starts in the background, so closing the terminal or the tab does not stop it.
- **Engine (option ক)**: phases, the task loop, gates, git commit and push, and resume are plain code
  (`pfdash/engine/runner.py`). Models are called only for role work and for judgment steps (checkpoint
  check, routing a change request, "missed tap or real bug", fix tasks). Each project's engine is its own
  background process.
- **Roles** run through the skill's own `tools/worker.py` on the model from `docs/product/models.json`
  (written with the skill's `tools/models.py`). The dashboard only switches Claude to `stream-json` so
  the live log can show commands and file edits. Skill updates reach the dashboard without a copy.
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
