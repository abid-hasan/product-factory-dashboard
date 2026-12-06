# Running in Antigravity (agy)

## Session
- Start agy in the project folder with the strongest Gemini model the model plan names, usually
  **Gemini 4 Neon (XHigh)**: `agy --model gemini-4-neon-xhigh`. Not an "Orchestrator (…)" model:
  that mode writes code with Hydrogen in one conversation and cannot start the separate roles this
  skill needs.
- Invocation: `/product-factory <idea>`, `/product-factory build`, `/product-factory resume`.

## Agents
Antigravity does not let a subagent choose its model, so every role runs through
`tools/worker.py` with the model the plan gives it — Gemini roles through `agy` itself, others
through `claude` or `codex`. Run independent roles in parallel (designer + architect, reviewer + QA)
as separate background shell commands, and wait for both.

## Before the user leaves the run alone (say this at the checkpoint)
- Restart the session with `agy --model gemini-4-neon-xhigh --dangerously-skip-permissions` in the
  project folder and run `/product-factory resume`, so no command waits for approval. Never do this
  in a folder with secrets.
- On Linux and Windows, set sleep to "never" while it runs; on macOS the run keeps the computer
  awake itself.
- Keep the terminal open.

## After a stop
`/product-factory resume` in a new agy session in the same folder.
