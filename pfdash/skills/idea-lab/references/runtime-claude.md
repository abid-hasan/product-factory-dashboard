# Running in Claude Code

- Session: model **Fable** (the strongest Claude model; the model plan names it), effort **High**. Invocation: `/idea-lab <idea>` or `/idea-lab review <path>`.
- Agents are installed in `~/.claude/agents/` (`il-scout`, `il-analyst`). Spawn a role the model plan
  marks **native** with the Agent tool: `subagent_type` set to the name and `model` set to the plan's
  model (`fable`, `opus`, `sonnet`, `haiku`). Other roles run through `tools/worker.py` with the Bash
  tool in the background; start the three scouts at once.
- Run the three scouts in parallel: three Agent calls in one message. Continue the analyst with
  SendMessage to its id for the final report, so it keeps its context.
- The panel script calls other CLIs (`claude -p`, `codex exec`, `agy`); run it with the Bash tool
  and a long timeout (it can take up to 10 minutes), or in the background and wait for it.
- If an `il-*` agent is not found, the agents are not installed: tell the user to run the installer
  from the idea-lab repo, and stop.
