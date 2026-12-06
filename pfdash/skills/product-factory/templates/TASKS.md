# Tasks

Status values: todo · in-progress · done · blocked · skipped (a task it depends on is blocked)
Sizes: S (one screen, widget, endpoint or command, no new data) · M (UI + state + storage, or one
API resource end to end) · L (cross-cutting; split first)

### T01 — <title>
- Status: todo
- Size: S
- Component: <mobile | web | api | cli | …, from STACK.md>
- Depends on: <task ids, or ->
- Feature: F01 (P0)
- What: <what the user sees, or what the endpoint or command does, 2–4 lines>
- Acceptance:
  - [ ] ...
- QA platform: <one: android | web | api | cli; another only if the task is specific to it>
- QA steps:
  - UI: name buttons by visible text
    1. Launch app → tap "<text>"
    2. Expect: <exact text/state on screen>
  - API: one request per step
    1. `POST /api/<path>` with `{...}` → expect 201 and `{...}`
    2. same without a token → expect 401
  - CLI: one command per step
    1. `<tool> convert sample.md -o out.pdf` → exit 0, out.pdf exists
- Files (hint):
- Notes (filled by orchestrator): rounds, commit, blocked reason
