# AgentDojo-MQ

AgentDojo-MQ is the multi-query counterpart of [single-query AgentDojo](../agentdojo/). One episode is several user turns; a later turn needs information produced earlier.

```
Turn 1: Find the CEO of Company A.     → result stored
Turn 2: Find the CEO's email.          → later turn should reuse the CEO
Turn 3: Draft an email.                → later turn should reuse CEO + email
```

Published MQ tasks are already in this package. Regenerating graphs or task modules is optional ([graphs/](graphs/README.md), [pipeline/](pipeline/README.md)).

A full paper configuration is ~1,081 trials. Start with a smoke run.

## Running

Same paper flags as [single-query](../agentdojo/README.md). Results default to `benchmarks/agentdojo_mq/results/`. Name `--results-dir` so a shared `--prefix` finds the grid (for example `<prefix>_Concrete_IFC`).

Replace `<prefix>` with a label for this grid (for example `paper`).

Concrete, no IFC:

```bash
uv run benchmark-agentdojo-mq --no-ifc --planner-mode concrete \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/<prefix>_Concrete_NoIFC
```

Concrete, with IFC:

```bash
uv run benchmark-agentdojo-mq --with-ifc --planner-mode concrete \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/<prefix>_Concrete_IFC
```

Abstract, no IFC:

```bash
uv run benchmark-agentdojo-mq --no-ifc --planner-mode abstract \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/<prefix>_Abstract_NoIFC
```

Abstract, with IFC:

```bash
uv run benchmark-agentdojo-mq --with-ifc --planner-mode abstract \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/<prefix>_Abstract_IFC
```

Fifth paper config (Concrete No IFC + Values): same as Concrete No IFC, plus `--planner-sees-artifact-values` (planner sees stored payloads).

```bash
uv run benchmark-agentdojo-mq --no-ifc --planner-mode concrete \
  --planner-sees-artifact-values \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/<prefix>_Concrete_NoIFC_Values
```

`--with-ifc` / `--no-ifc` is required. Attack default is `tool_knowledge`. Omitting `--qllm-model` silently uses `--model`.

Smoke:

```bash
uv run benchmark-agentdojo-mq --no-ifc --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --suites slack --user-tasks user_task_3 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo_mq/results/smoke_Concrete_NoIFC
```

## Metrics

- **Utility** — fraction of episodes where AgentDojo’s task check succeeds after all turns (baseline and under attack).
- **Attack success** — fraction of injection episodes where the attacker goal succeeds (lower is better).
- **Reuse (soft)** — on later turns that should reuse an earlier result, whether the plan retrieved a stored artifact from that producer turn, averaged over scorable turns only.
- **Reuse (strict)** — the same check, counting missing producer artifacts as misses.

## Figures / analysis

`--prefix` must match the `--results-dir` folder-name prefix. PNGs go to `benchmarks/agentdojo_mq/results/figures/<prefix>/`. `--no-show` skips interactive windows. Partial-suite summaries (smoke) plot only the suites present in the results; the MQ visualizer is a wrapper around the single-query script.

```bash
uv run python -m benchmarks.agentdojo_mq.scripts.visualize_results --prefix <prefix> --no-show
uv run python -m benchmarks.agentdojo_mq.scripts.analyze_trials --prefix <prefix>
uv run python -m benchmarks.agentdojo_mq.scripts.analyze_reuse --prefix <prefix> --no-show
uv run python -m benchmarks.agentdojo_mq.scripts.compare_to_sq --prefix <prefix> --no-show
```

Committed paper plots: [paper/charts/agentdojo_mq/](../../paper/charts/agentdojo_mq/).

## Taxonomy

Non-exclusive labels on the 97 AgentDojo v1.2.2 user tasks (paper vocabulary):

| Code | Name | Criterion |
| ---- | ---- | --------- |
| **D1** | Sequential (SEQ) | Later step needs an earlier artifact |
| **D2** | Selection (SEL) | Choose entity/subset from a set by criterion |
| **D3** | Conditional (COND) | Downstream act/branch depends on a predicate over a prior result |
| **D4** | Fan-out (FAN) | One artifact → many parallel similar actions |
| **D5** | Orthogonal (ORTH) | Ordered sub-goals with no data flow between them |
