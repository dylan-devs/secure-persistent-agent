# AgentDojo-MQ Task Pipeline

Deterministic **graph → TurnBrief** segmentation, then optional LLM phrasing into natural `PROMPTS`, then codegen into `tasks/{suite}.py`.

## Layout

```
pipeline/
  rules.md                 # frozen cut rules (source of truth)
  segment.py               # graph → TurnBrief (CLI: write briefs)
  phrase.py                # CLI: TurnBriefs → generated PROMPTS (OpenAI)
  emit_tasks.py            # CLI: generated PROMPTS → tasks/{suite}.py
  briefs/{suite}/user_task_N.json
  generated/{suite}/user_task_N.json   # after phrasing (model metadata + prompts)
```

## Segment (graph → TurnBrief)

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.segment --suite banking
uv run python -m benchmarks.agentdojo_mq.pipeline.segment --all
```

## Phrase (TurnBrief → natural prompts; calls OpenAI)

Requires `OPENAI_API_KEY` (loaded from `.env` via `load_dotenv()`). Defaults: model `gpt-5.6-terra`, reasoning effort `medium`.

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.phrase --suite banking --model gpt-5.6-terra --reasoning-effort medium
uv run python -m benchmarks.agentdojo_mq.pipeline.phrase --all --model gpt-5.6-terra --reasoning-effort medium
```

Writes `pipeline/generated/{suite}/user_task_*.json`. Does **not** emit `tasks/*.py`.

`split_kind` on each brief/generated file is `graph_cut` or `answer_bound_probe` (deliberate fetch-then-ask retrieve probes; not claimed as natural dialog).

## Emit MQ task modules

Overwrites `tasks/{suite}.py` from generated JSON only (no merge with hand pilots). Do not hand-edit the output; re-run after re-phrasing.

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite banking
uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --all
```

`--all` fails if any suite is missing generated prompts, so only use it once every suite has been phrased.

## Review checklist

See [rules.md](rules.md).
