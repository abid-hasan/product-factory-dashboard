# The model panel

Different models know different products, markets and habits. Asking several of them on their own,
then comparing, catches blind spots one model would miss. The panel only votes on the feature list;
it never browses or writes the report.

## Inputs (written by the analyst into `<output>/panel/`)

`brief.md` — at most ~800 words, plain English:

- the idea in two lines, who it is for, where, platforms, how it earns
- the five most important findings from competitors, users and trends, one line each
- nothing else: no source lists, no long quotes

`features.json` — the feature list, compact:

```json
[
  {"id": "F01", "name": "Quick add", "what": "Add a task from anywhere in one step", "group": "table-stakes"},
  {"id": "F02", "name": "Natural-language dates", "what": "Type 'tomorrow 5pm' to set the date", "group": "differentiator"}
]
```

`group` is one of `table-stakes`, `differentiator`, `trend`, `skip`.

## What each model is asked

`tools/panel.py` sends every model the same prompt: the brief, the features, and this task —
rate every feature `must`, `should`, `could` or `skip` for a first version, with a reason of at
most 15 words; name up to 5 important features that are missing; give a two-sentence overall view.
The answer must be JSON:

```json
{
  "ratings": [{"id": "F01", "verdict": "must", "why": "..."}],
  "missing": [{"name": "...", "why": "..."}],
  "overall": "..."
}
```

## Models

`tools/models.json` lists the models and the command that runs each one. The script uses every
entry whose command is installed, up to `--max` (default 10), and runs them in parallel. Out of the
box it knows Claude Code models (`claude -p`), Codex models (`codex exec`) and Gemini through the
Antigravity CLI (`agy`). To add one — another Gemini model, a local model, an API you have — add an
entry with its command; `{prompt}` is replaced by the prompt and `{out}` by a file the model writes
its answer to, for tools that write one.

Choose the panel for spread, not size: different companies first, then different sizes from the
same company. Turn a model off with `"enabled": false`.

## Output

- `panel/<model-id>.json` — each model's parsed answer (or its error)
- `panel/summary.json` and `panel/SUMMARY.md` — per feature: votes, average score (must 3, should 2,
  could 1, skip 0), agreement (share of the most common verdict), and a flag when models are two or
  more steps apart; missing features with how many models named them; each model's overall view

## Running it

```bash
python3 <skill folder>/tools/panel.py --dir <output>/panel            # all available models
python3 <skill folder>/tools/panel.py --list                          # show which models are available
python3 <skill folder>/tools/panel.py --dir <output>/panel --models claude-opus-5-5,gpt-6.2-astra
```

It exits with code 2 when fewer than 3 models answered. A model that hits a quota or rate limit is
reported as such and skipped; do not retry it in the same run.
