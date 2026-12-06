# Half 2 — Build (user not needed)

The user approved and may be busy or gone. Decide, log the decision in DECISIONS.md, keep going.
Every command (install, gates, run, build) comes from the component's section in
`docs/product/STACK.md`; never assume a framework.

## Before the first step

- On macOS keep the computer awake for the whole of Half 2: start `caffeinate -dims -w <pid of
  this session's process>` in the background, so it ends by itself if the session dies; restart it
  on resume. On Linux and Windows this is the user's job, said at the checkpoint.
- Note the start time in STATE.md; the time budget counts from approval.

## 6. Skeleton and repo

1. Brief `pf-architect` (skeleton mode) with IDEA, PRD, DESIGN, STACK, the user's language and the
   absolute path of `templates/TASKS.md`. It produces:
   - every component in the folder STACK.md gives it, created with the official generator. The
     project root already holds `docs/product/`, so generators that need an empty folder run in a
     temporary folder with non-interactive flags and the result is moved in
   - folder structure, state and data layer, routing, i18n for every IDEA language, and for an `api`:
     database schema and migrations, auth if the PRD needs it, a health endpoint, `.env.example`
   - the theme built from DESIGN.md tokens (light and dark) in the stack's own theme system, nothing
     hard-coded in UI code
   - the app's name, launcher icon (from `docs/product/assets/icon.svg`) and splash on every
     platform, so QA screenshots and notifications show the real product from the first task
   - strict lint and type-check config for each component
   - `.gitignore` covering build output, dependencies, virtualenvs, `.env`, local databases
     (`*.sqlite3`, `*.db`), uploaded media, signing files (`key.properties`, `*.jks`, `*.keystore`),
     `docs/product/qa/`, `docs/product/LOCAL.md`, `docs/product/.briefs/`, `docs/product/.workers.json`
     and `release/builds/`
   - the project's agent rules — both `CLAUDE.md` and `AGENTS.md` with the same content, so either
     tool follows them: the components and their stacks, folder rules, how to run each gate, "read
     docs/product/DESIGN.md and the mockups before any UI work" (when there is a UI), "no test
     files"
   - `docs/product/ARCHITECTURE.md`, including how the components talk to each other (API contract,
     base URL per environment)
   - `docs/product/TASKS.md`: every P0 then P1 story split into S or M tasks, each tied to one
     component and listing the tasks it depends on, ordered so each builds on the last
2. Gates: run each component's install command and gates from STACK.md (lint/analyze and type check
   with zero errors, debug build succeeds). Failures go back to the architect, at most 3 times. If
   it still fails, or the failure needs something only the user can do (accept a licence, install
   a toolchain, sign in), stop building: write the report with the exact error and what the user
   must do, and end the run. Never accept licences or terms yourself.
3. Repo (you, the orchestrator):
   ```bash
   git init -b main && git add -A && git commit -m "chore: project skeleton"
   gh repo create <owner>/<repo-name> --private --source . --push
   ```
   Before this and every later commit, check `git status --short`: nothing from the ignore list
   above (build output, dependencies, `.env`, databases, signing files, screenshots, binaries). Add
   a missing pattern to `.gitignore` instead of committing it. If `gh` is not signed in as the IDEA.md owner, do not switch accounts: keep
   committing locally, log it in DECISIONS.md, and put it at the top of the report.

## 7. Build loop

For each task in TASKS.md with `Status: todo`, top to bottom. If a task it depends on is `blocked`
or `skipped`, set it `skipped` with the reason and move on; skipped tasks do not count towards the
three-blocked-in-a-row stop.

1. Set it `in-progress` in TASKS.md and STATE.md (`Stage: coder`, `Round: 1`).
2. **Coder** (`pf-coder-light` for S, `pf-coder` for M/L). Brief: the task block verbatim, its
   component and that component's STACK.md section, the DESIGN.md sections it touches and the
   mockup PNGs of the screens it builds (`docs/product/design/mockups/`),
   ARCHITECTURE.md rules, files likely involved. The coder runs lint and type check only; it never
   builds for a device or runs the product — that is QA's job.
3. **Gates** (you, `Stage: gates`): the task's component gates from STACK.md — zero lint/type
   errors — and one debug build. When the task changes an API contract, also run the lint and type
   gates of the components that call it. A failure goes back to the coder with the exact error
   output and counts as a round (`Round` +1), like any other failure. A failure the coder cannot
   fix because it needs the user (licence, toolchain) blocks the task with that reason. The debug
   build is the one QA installs; QA does not build again.
4. **Reviewer and QA in parallel** (`Stage: review+qa`):
   - Reviewer (`pf-reviewer`, or `pf-reviewer-deep` for L), who runs lint and type check only,
     never a build. Brief: the task block, the paths to
     PRD, DESIGN and STACK, and how to see the change: `git diff HEAD -- . ':(exclude)docs/product'` and
     `git ls-files -o --exclude-standard -- . ':(exclude)docs/product'` for new files. Not the
     coder's summary.
   - `pf-qa`. Brief: task id, QA steps, the platform from the task block, the debug build's path,
     and the absolute path of `references/surfaces.md`. One platform per task: the interactive one
     (android, web, api or cli) unless the task is specific to another platform. QA checks only
     that task's acceptance steps, in the default language and light mode; other languages, RTL,
     dark mode and the other platforms are covered by the regression pass.
5. Verdicts:
   - reviewer PASS (no must-fix) and QA PASS → commit `feat(<area>): <task-id> <task title>`, push,
     and set `Stage: committed`.
     Append the reviewer's polish items to `docs/product/POLISH.md`.
   - any must-fix from the reviewer or a QA FAIL → `Round` +1, send the coder the must-fix list
     and/or QA's failing step and evidence path, then repeat from 3. Re-run only the checker that
     failed, unless the fix touched what the other one checked.
   - a QA failure caused by a missed tap or click, not a product bug, goes back to QA, at most twice
     per task; after that it counts as a real failure.
   - still failing after 3 rounds → `Status: blocked` with the reason, then park the work without
     touching the bookkeeping: `git stash push -u -m "<task-id>" -- . ':(exclude)docs/product'`.
     List the stash in the report and move on.
6. Set `done` with the commit hash, `Stage: -`. Next task.

**Regression pass** after every 5 done tasks (`Tasks since regression` in STATE.md): first make a
debug build for every platform this computer can build (STACK.md has one per platform), then one
`pf-qa` over the main flows on every interactive platform — in the default language, one more
language (an RTL one if the app has it) and dark mode — plus a launch smoke test on each other
platform. Each failure becomes an S fix task right after the current position in
TASKS.md and goes through the loop once.

When QA, regression or release starts servers, databases or apps, it stops them when it is done.

## 8. Design QA

Skip when the product has no UI. Otherwise brief `pf-designer` (design-QA mode) with DESIGN.md, the
mockups folder and the whole `docs/product/qa/` folder. Must-fix items become S tasks at the end of TASKS.md and go
through the loop; nice-to-have items go to POLISH.md. One round only. Set `Design QA done: yes`.

## 9. Release prep

Brief `pf-release` with IDEA, PRD, DESIGN, STACK, the user's language and the absolute paths of
`references/release.md` and `references/surfaces.md`. Commit
`chore(release): store assets, deploy files and release checklist` and push. Binaries in
`release/builds/` stay on this computer.

## 10. Report

Fill `templates/REPORT.md` into `docs/product/REPORT.md`, in the user's language, commit and push.
Lead with what the user must do next. Stop the keep-awake process. Then tell the user, in one short
message, that the run is finished and where the report is.

## Resume

Read STATE.md, TASKS.md and `git status`, then:

- phase before `checkpoint` → continue that phase; agents from the old session are gone, so brief
  new ones with the files written so far.
- phase `checkpoint` → if `Approved for build: yes`, start Half 2; otherwise show the checkpoint
  message again and wait for approval.
- phase `skeleton` → if there is no commit yet, clear everything except `docs/product/` and the
  dot-folders (`git clean -fdx -e docs/product` in a git folder, otherwise delete the other entries)
  and start the skeleton again. If there is a commit but `Repo: local only`, run the
  `gh repo create … --push` step again.
- phase `build` with a task `in-progress` → first look for its commit (`git log --oneline --grep
  "<task-id> "`): if it is there, the task finished — push, mark it `done` and go on. Otherwise
  never trust a half-finished stage: park any uncommitted product changes with
  `git stash push -u -m "<task-id> resume" -- . ':(exclude)docs/product'`, keep the `Round` number,
  and restart the task at the coder.
- later phases → redo the phase from its start; each one is safe to repeat.

Restart the keep-awake process, then log the resume in STATE.md. Agents from the old session are
gone; brief new ones.
