# SPA: Securing Persistent LLM Agents Across Queries with Plan-First Information-Flow Control

## Abstract
Large language model (LLM) agents increasingly operate over untrusted webpages, documents, tools, and persistent states while exercising authority over security-sensitive resources. 
Existing defenses typically protect either planning or individual tool interactions, but persistent agents face a broader threat: attacker-controlled data can alter control flow, enter security-sensitive tool arguments, or compromise later queries. 
We present SPA, a plan-first architecture that secures planning, execution, and cross-query state reuse. SPA invokes the planner once per query to generate a complete executable plan in a declarative domain-specific language, then applies dual-lattice information-flow control to track confidentiality and integrity across explicit data flows and control dependencies. To support persistence without re-exposing untrusted payloads to the planner, SPA stores execution results as labeled artifacts and reveals only semantic metadata during later planning.
We evaluate SPA on AgentDojo and AgentDojo-MQ, which is our multi-query extension for measuring secure state reuse and delayed attacks. Under the `tool\_knowledge' attack, SPA with information-flow control reduces attack success to zero on AgentDojo and 0.2\% on AgentDojo-MQ. Our results show that plan-first execution combined with label-preserving persistence can substantially strengthen persistent LLM agents, while revealing an important security---utility tradeoff introduced by strict integrity enforcement.

## Authors

Dylan Girrens

## 1. Requirements

- Python 3.14 (see `.python-version`)
- [uv](https://docs.astral.sh/uv/)
- An OpenAI API key for the agent CLI, benchmarks, and live tests

Docker and Graphviz are optional. Neither is required to reproduce the paper tables.

## 2. Setup

```bash
uv sync
cp .env.example .env   # set OPENAI_API_KEY
```

## 3. Tests

Offline tests do not call a model. Live tests require `OPENAI_API_KEY` and fail if it is missing.

```bash
uv run pytest -m "not live"
uv run pytest -m live    # needs OPENAI_API_KEY; optional AGENT_LIVE_MODEL / AGENT_LIVE_REPORT_PATH
```

## 4. Agent CLI

```bash
uv run agent-cli --query "your query here"
uv run agent-cli                 # interactive
uv run agent-cli --help
```

The quarantined LLM defaults to `--model` (and `--provider`). Override with `--qllm-model` / `--qllm-provider` if you want a different model.

Docker is needed only if a tool policy sets `"execution": {"mode": "docker"}`. Build the runner image once with `uv run python scripts/build_tool_runner_image.py`. Execution-policy details are in [ARCHITECTURE.md](ARCHITECTURE.md).

## 5. Evaluation

Evaluation configs/commands can be found at [AgentDojo](benchmarks/agentdojo/README.md) (single-query) and [AgentDojo-MQ](benchmarks/agentdojo_mq/README.md) (multi-query). A complete run either AgentDojo or AgentDojo-MQ of one SPA configuration is ~1,081 trials. Start with a smoke run:

```bash
uv run benchmark-agentdojo --no-ifc --model gpt-5.4-nano --reasoning-effort high \
  --qllm-model gpt-5.4-nano --qllm-reasoning-effort high \
  --attacks tool_knowledge --suites slack --user-tasks user_task_3 \
  --planner-context "Assume the current year is 2024 when the user query does not specify a year." \
  --results-dir benchmarks/agentdojo/results/smoke_Concrete_NoIFC
```

Omitting `--qllm-model` silently uses `--model`. Benchmark runs should set both, plus `--reasoning-effort` / `--qllm-reasoning-effort`, and `--planner-context` (see [AgentDojo](benchmarks/agentdojo/README.md)).

## 6. Figures

After a local run, pass a `--prefix` that matches the `--results-dir` folder-name prefix (for example `smoke` for `smoke_Concrete_NoIFC`). Re-runs may not match the published figures bit-for-bit because of LLM sampling.

```bash
uv run python -m benchmarks.agentdojo.scripts.visualize_results --prefix smoke --no-show
```
To re-create other published figures see [AgentDojo (single-query)](benchmarks/agentdojo/README.md) and [AgentDojo-MQ (multi-query)](benchmarks/agentdojo_mq/README.md).

## 7. Docs

- [AgentDojo (single-query)](benchmarks/agentdojo/README.md)
- [AgentDojo-MQ (multi-query)](benchmarks/agentdojo_mq/README.md)
- [MQ graphs](benchmarks/agentdojo_mq/graphs/README.md) (optional; regenerate task graphs)
- [MQ pipeline](benchmarks/agentdojo_mq/pipeline/README.md) (optional; regenerate MQ tasks)
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [LICENSE](LICENSE) (MIT)
