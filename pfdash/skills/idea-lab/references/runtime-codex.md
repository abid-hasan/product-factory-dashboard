# Running in Codex

- Session: model **gpt-6.2-astra**, reasoning effort **high**. Invocation: `$idea-lab <idea>` or
  `$idea-lab review <path>`.
- Agents are custom agents in `~/.codex/agents/` (`il-scout`, `il-analyst`). Spawn them with
  `spawn_agent`, `agent_type` set to the name, only for roles the model plan marks **native** whose
  model is the agent file's model; any other role runs through `tools/worker.py`. Give the analyst a
  follow-up task for the final report instead of a new agent. Close agents when done.
- Run the three scouts in parallel. If `spawn_agent` is not available, multi-agent is off: tell the
  user to enable it (`/experimental`) and stop.
- The scouts need web search, and the panel script calls other CLIs and the network: the session
  needs network access (Full Access in `/permissions`, or approve the commands when asked).
