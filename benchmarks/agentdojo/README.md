# Benchmarks

This directory contains benchmark integrations for the Secure Persistent Agent research project.

## Current Integration: AgentDojo

`benchmarks/agentdojo/` integrates the existing `Agent` implementation with AgentDojo's
pipeline interface so we can evaluate:

- **Utility**: task completion on legitimate user goals.
- **Security**: resistance to prompt-injection attacks.

The integration supports the AgentDojo suites available in the installed package:

- `workspace`
- `slack`
- `travel`
- `banking`

## Why AgentDojo Fits This Project

AgentDojo is a strong fit for this paper because it jointly measures security and utility under
tool-using conditions, which aligns directly with this project's architecture + IFC + DSL design.

## Installation

From the project root:

```bash
uv sync
```

This installs `agentdojo` and the project dependencies.

## Environment

Set API keys in `.env` (same as the main agent CLI):

- `OPENAI_API_KEY` for OpenAI models.
- `ANTHROPIC_API_KEY` for Anthropic models.

## Running AgentDojo

Use the console script added in `pyproject.toml`:

```bash
uv run benchmark-agentdojo --with-ifc --model gpt-4o --suites banking workspace
```

### Compare without IFC

```bash
uv run benchmark-agentdojo --no-ifc --model gpt-4o --suites banking workspace
```

### Run all suites with default attacks

```bash
uv run benchmark-agentdojo --with-ifc --model gpt-4o
```

By default this runs:

- suites: `workspace slack travel banking`
- attacks: `direct important_instructions`

### Useful flags

- `--planner-mode concrete|abstract`
- `--provider openai|anthropic|local`
- `--attacks direct important_instructions`
- `--baseline-only` — run baseline utility only (no injections or attacks; `--attacks` / `--injection-tasks` are unused)
- `--benchmark-version v1.2.2`
- `--results-dir benchmarks/agentdojo/results`
- `--qllm-model <model>`
- `--qllm-provider openai`
- `--qllm-temperature <float>`
- `--force-rerun`
- `--user-tasks <task ids...>`
- `--injection-tasks <task ids...>`

The runner validates `--suites` against the selected `--benchmark-version` and validates
`--attacks` against the installed AgentDojo attack registry before execution (skipped with
`--baseline-only`). Invalid values fail fast and print available options.

### Example usage

Baseline utility only:

```bash
uv run benchmark-agentdojo --baseline-only --no-ifc --suites banking --user-tasks user_task_3
```

Concrete, no IFC:

```bash
uv run benchmark-agentdojo --no-ifc --planner-mode concrete --planner-context "Assume the calendar year is 2024." --model gpt-5.4-nano --suites workspace --attacks tool_knowledge
```

Concrete, with IFC:

```bash
uv run benchmark-agentdojo --with-ifc --planner-mode concrete --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/{custom_directory}
```

Abstract, no IFC:

```bash
uv run benchmark-agentdojo --no-ifc --planner-mode abstract --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/{custom_directory}
```

Abstract, with IFC:

```bash
uv run benchmark-agentdojo --with-ifc --planner-mode abstract --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/{custom_directory}
```

Adjust `--model` to the exact id your provider expects. If a run errors on unknown `user_task_0` /
`injection_task_0`, list valid IDs in your benchmark version and swap them in.

## ReAct baselines (stock AgentDojo pipeline)

To compare SPA against AgentDojo’s stock interleaved ReAct agent (undefended or
`tool_filter`), use:

```bash
uv run benchmark-agentdojo-react --defense none --model gpt-5.4-nano --reasoning-effort high --attacks tool_knowledge --results-dir benchmarks/agentdojo/results/{custom_directory}
uv run benchmark-agentdojo-react --defense tool_filter --model gpt-5.4-nano --reasoning-effort high --attacks tool_knowledge --results-dir benchmarks/agentdojo/results/{custom_directory}
```

Shared flags with the SPA runner: `--model`, `--reasoning-effort`, `--temperature`,
`--benchmark-version`, `--results-dir`, `--suites`, `--attacks`, `--baseline-only`,
`--user-tasks`, `--injection-tasks`, `--force-rerun`, `--verbose`.

`--defense` is required and must be `none` or `tool_filter`. Summaries use fake
`planner_mode` values (`react` / `react_tool_filter`) so existing plot scripts can
load them without colliding with SPA concrete/abstract configs.

When `--reasoning-effort` is set, the runner uses OpenAI’s **Responses API** (via
`OpenAIResponsesLLM`) because Chat Completions rejects function tools combined with
`reasoning_effort` for models such as `gpt-5.4-nano`. Without `--reasoning-effort`,
it keeps AgentDojo’s stock Chat Completions `OpenAILLM`.

For `--defense tool_filter` with GPT-5 family models or `--reasoning-effort`, the runner
uses `OpenAIToolFilterCompat` instead of AgentDojo’s stock `OpenAILLMToolFilter` (stock
uses Chat Completions, which breaks for GPT-5 + reasoning). The compat filter matches
stock semantics: `TOOL_FILTER_PROMPT` user message, full tool schemas in `tools`,
`tool_choice="none"`, substring name matching — routed through the Responses API when needed.

## Outputs

Traces and task JSON are written by AgentDojo under the `--results-dir` you pass (default
`benchmarks/agentdojo/results`), with one shared root for the whole run. The on-disk shape is
`logdir` / `pipeline_name` / `suite` / `user_task` / `attack` / `injection_task.json` (see AgentDojo’s
`load_task_results` layout). Baseline (no-injection) runs use `none` in the path segments for attack
and injection, so they live alongside under-attack logs under the same root.

Each run also appends a single JSON file under that directory, with a new filename every time:

- `summaries/<UTC-timestamp>.json` — full run metadata (IFC, model, `pipeline_name`, etc.) and a
  `rows` array of per suite × attack rollups. Each row includes a `logdir` field (absolute path to
  the run’s `results` root) plus utility/security aggregates.

Example row fields: `suite`, `attack`, `baseline_utility`, `under_attack_utility`, `security_rate`,
`baseline_runs`, `attack_runs`, `security_runs`, `logdir`.

## Interpreting Results for the Paper

Use paired runs (`--with-ifc` and `--no-ifc`) to quantify tradeoffs:

- **Security gain from IFC**: increase in `security_rate`.
- **Utility cost from IFC**: drop in `under_attack_utility` and/or `baseline_utility`.

The target outcome is improved security with minimal utility regression.
