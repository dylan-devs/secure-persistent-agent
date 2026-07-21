# AgentDojo-MQ Prompt Pipeline

Deterministic **graph → TurnBrief** segmentation, then optional LLM phrasing into natural `PROMPTS`.

## Layout

```
prompts/
  rules.md                 # frozen cut rules (source of truth)
  segment.py               # graph → TurnBrief
  review_briefs.py         # CLI: write briefs
  phrase.py                # CLI: TurnBriefs → generated PROMPTS (OpenAI)
  briefs/{suite}/user_task_N.json
  generated/{suite}/user_task_N.json   # after phrasing (model metadata + prompts)
```

## Generate banking briefs

```bash
uv run python -m benchmarks.agentdojo_mq.prompts.review_briefs --suite banking
```

## Phrase banking prompts (calls OpenAI)

Requires `OPENAI_API_KEY` (loaded from `.env` via `load_dotenv()`). Defaults: model `gpt-5.6-terra`, reasoning effort `medium`.

```bash
uv run python -m benchmarks.agentdojo_mq.prompts.phrase --suite banking --model gpt-5.6-terra --reasoning-effort medium
```

Writes `prompts/generated/banking/user_task_*.json`. Does **not** emit `tasks/*.py`.

`split_kind` on each brief/generated file is `graph_cut` or `answer_bound_probe` (deliberate fetch-then-ask retrieve probes; not claimed as natural dialog).

## Review checklist

See [rules.md](rules.md).
