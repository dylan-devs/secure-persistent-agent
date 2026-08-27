# AgentDojo (single-query)

SPA adapter for AgentDojo v1.2.2: utility on the four suites (`workspace`, `slack`, `travel`, `banking`) and attack success under indirect prompt injection. Default attack is `tool_knowledge`.

A full paper configuration is ~1,081 trials (97 baseline + 949 attack). Start with the smoke command.

## Paper reproduction

Shared flags (all SPA paper runs):

- Model: `gpt-5.4-nano`, `--reasoning-effort high`
- Quarantined LLM: `--qllm-model gpt-5.4-nano --qllm-reasoning-effort high`
- Attack: `tool_knowledge` (this is the runner default)
- Suites: all four; `--benchmark-version v1.2.2`
- `--planner-context "Assume the current year is 2024 when the user query does not specify a year."`
- `--results-dir` names must share a prefix so figure scripts can find the grid, e.g. `benchmarks/agentdojo/results/<prefix>_Concrete_IFC`

Because AgentDojo's simulators are dated 2024, the benchmark runs used to generate the paper's results pass an explicit current-year assumption via `--planner-context`, appending it to the `Additional System Context` block of SPA's planner prompt.

Replace `<prefix>` with a label for this grid (for example `paper`).

Concrete, no IFC:

```bash
uv run benchmark-agentdojo --no-ifc --planner-mode concrete \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/<prefix>_Concrete_NoIFC
```

Concrete, with IFC:

```bash
uv run benchmark-agentdojo --with-ifc --planner-mode concrete \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/<prefix>_Concrete_IFC
```

Abstract, no IFC:

```bash
uv run benchmark-agentdojo --no-ifc --planner-mode abstract \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/<prefix>_Abstract_NoIFC
```

Abstract, with IFC:

```bash
uv run benchmark-agentdojo --with-ifc --planner-mode abstract \
  --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --benchmark-version v1.2.2 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/<prefix>_Abstract_IFC
```

Omitting `--qllm-model` silently uses `--model`. Paper runs should set both plus matching reasoning effort.

## Smoke

One suite and one user task:

```bash
uv run benchmark-agentdojo --no-ifc --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --suites slack --user-tasks user_task_3 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/smoke_Concrete_NoIFC
```

## Flags

| Flag | Role |
| ---- | ---- |
| `--with-ifc` / `--no-ifc` | Required. Enable or disable IFC. |
| `--planner-mode concrete\|abstract` | Concrete is the paper default. |
| `--baseline-only` | Utility only (no injections or attacks). |
| `--force-rerun` | Re-run trials that already have results on disk. |
| `--qllm-model` | Quarantined LLM; omit to reuse `--model`. |
| `--planner-context` | Optional text appended to Additional System Context.  |
| `--planner-sees-artifact-values` | Expose stored payloads to the planner. Rarely needed on single-query. |


## Outputs

Traces land under `--results-dir` (default `benchmarks/agentdojo/results`). Each run also writes `summaries/<UTC-timestamp>.json`.

## Figures / analysis

`--prefix` must match the `--results-dir` folder-name prefix. PNGs go to `benchmarks/agentdojo/results/figures/<prefix>/`. `--no-show` skips interactive windows. Partial-suite summaries (smoke) plot only the suites present in the results.

```bash
uv run python -m benchmarks.agentdojo.scripts.visualize_results --prefix <prefix> --no-show
uv run python -m benchmarks.agentdojo.scripts.analyze_trials --prefix <prefix>
uv run python -m benchmarks.agentdojo.scripts.compare_results --a <old> --b <new>
uv run python -m benchmarks.agentdojo.scripts.find_attack_successes --prefix <prefix>
```

Committed paper plots: [paper/charts/agentdojo/](../../paper/charts/agentdojo/).
