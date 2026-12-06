# Running in Codex

## Session
- Model **gpt-6.2-astra** (the strongest Codex model), reasoning effort **high** for this orchestrator session
  (`codex -m gpt-6.2-astra -c model_reasoning_effort="high"`, or `/model` inside Codex).
- Invocation: `$product-factory <idea>`, `$product-factory build`, `$product-factory resume`
  (Codex calls skills with `$`; it also picks the skill up when the user describes the task).

## Agents
The agents are installed as custom agents in `~/.codex/agents/<name>.toml` with the names in
SKILL.md (`pf-pm`, `pf-coder-light`, …). Spawn them with `spawn_agent`, `agent_type` set to the
agent name, and a full brief as the task, for roles the model plan marks **native** whose model is
the agent file's model. A role on another model — another company's, or a different OpenAI model
than the agent file — runs through `tools/worker.py` instead (see SKILL.md); the agent file's model
always wins on a spawn.

- Give an agent that already holds useful context (the PM going from research to PRD, a coder
  receiving a fix list) a follow-up task instead of spawning a new one.
- Close agents you are done with (`close_agent`); open agents count against the concurrency limit.
- Run agents in parallel only where SKILL.md says so (designer + architect, reviewer + QA); one
  task at a time, never two coders at once.

If `spawn_agent` is not available, multi-agent is off: tell the user to enable it (`/experimental`
in Codex, or `[features]` in `~/.codex/config.toml`) and stop. If a `pf-*` agent type is not
listed, the agents are not installed: tell the user to run the installer from the product-factory
repo, and stop.

## Before the user leaves the run alone (say this at the checkpoint)
- Switch this session to **Full Access** (no approval prompts, no sandbox) with `/permissions`
  (older Codex: `/approvals`), because the build needs the network (`gh`, package installs), the
  emulator or simulator, and local servers. If the session cannot switch, restart it in the project
  folder with
  `codex --dangerously-bypass-approvals-and-sandbox -m gpt-6.2-astra` and run
  `$product-factory resume`. Never do this in a folder with secrets.
- The run keeps a Mac awake by itself during the build; on Linux and Windows, set sleep to
  "never" while it runs (or turn on "Prevent sleep while running" in `/experimental`).
- Keep the terminal open.

## After a stop
`$product-factory resume` in a new session in the same folder.
