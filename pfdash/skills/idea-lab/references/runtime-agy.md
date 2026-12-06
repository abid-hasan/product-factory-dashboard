# Running in Antigravity (agy)

- Session: start agy with the strongest Gemini model the model plan names, usually
  `agy --model gemini-4-neon-xhigh` (not an "Orchestrator (…)" model). Invocation:
  `/idea-lab <idea>` or `/idea-lab review <path>`.
- Antigravity subagents cannot choose a model, so the scouts and the analyst run through
  `tools/worker.py` with the plan's models. Start the three scouts as three background shell
  commands and wait for all three.
- Scouts need web search: Gemini scouts get it from agy; Claude and Codex scouts from their own tools.
- The panel script works the same here.
