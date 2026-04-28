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
tool-using conditions, which aligns directly with this project's IFC + DSL design.

## Additional Benchmark Candidates

The following are good future candidates for extending this folder:

- **InjecAgent** (security-heavy, indirect prompt injection through tool output)
- **ASB / Agent Security Bench** (broad security attack coverage)
- **AgentHarm** (harmful multi-step behavior red-teaming)
- **tau-bench** (utility/policy-following tool use)
- **GAIA** (general multi-step utility benchmark)
- **BFCL** (function-calling utility and schema adherence)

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
- `--benchmark-version v1.2.2`
- `--results-dir benchmarks/agentdojo/results`
- `--qllm-model <model>`
- `--qllm-provider openai`
- `--qllm-temperature <float>`
- `--force-rerun`
- `--user-tasks <task ids...>`
- `--injection-tasks <task ids...>`

The runner validates `--suites` against the selected `--benchmark-version` and validates
`--attacks` against the installed AgentDojo attack registry before execution. Invalid values fail
fast and print available options.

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
