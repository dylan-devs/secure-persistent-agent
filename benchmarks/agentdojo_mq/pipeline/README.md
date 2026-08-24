# AgentDojo-MQ task pipeline

Published MQ tasks are already in the repo. These steps are optional and are not required to run the eval.

Phrasing calls OpenAI and needs `OPENAI_API_KEY`.

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.segment --all
uv run python -m benchmarks.agentdojo_mq.pipeline.phrase --all --model gpt-5.4-nano --reasoning-effort high
uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --all
```

Per-suite: pass `--suite banking` (or another suite) instead of `--all`.
