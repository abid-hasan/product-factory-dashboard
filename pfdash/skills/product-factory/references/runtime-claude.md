# Running in Claude Code

## Session
- Recommended session model: **Fable** (the strongest Claude model), effort **High** — the model plan
  names it. Opus works too.
- Invocation: `/product-factory <idea>`, `/product-factory build`, `/product-factory resume`.

## Agents
The agents are installed in `~/.claude/agents/` with the names in SKILL.md (`pf-pm`, `pf-coder-light`,
…). Spawn a role the model plan marks **native** with the Agent tool: `subagent_type` set to the
agent name and `model` set to the plan's model (`fable`, `opus`, `sonnet` or `haiku`); effort
comes from the agent file. Roles on other companies' models run through `tools/worker.py` with the
Bash tool in the background (see SKILL.md).

- Continue an agent that already holds useful context (the PM going from research to PRD, a coder
  receiving a fix list) with SendMessage to its id instead of spawning a new one.
- Run agents in parallel only where SKILL.md says so (designer + architect, reviewer + QA): send
  both Agent calls in one message. One task at a time, never two coders at once.

If an agent name is not found, the user has not installed the agents: tell them to run the
installer from the product-factory repo, and stop.

## Before the user leaves the run alone (say this at the checkpoint)
- Permission mode **Bypass permissions** for this session, otherwise the run stops at the first
  permission prompt.
- The run keeps a Mac awake by itself during the build; on Linux and Windows, set sleep to
  "never" while it runs (or use the desktop app's keep-awake setting).
- Keep the session open; do not close the app or the terminal.

## After a stop
`/product-factory resume` in a new session in the same folder.
