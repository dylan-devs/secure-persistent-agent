# SPA: Secure Plans for Persistent LLM Agents

## Abstract
LLM agents read inboxes, browse the web, and call payment APIs on a user's behalf, and every tool reply joins the model's context.
A single malicious email, webpage, or tool can therefore rewrite the plan, leak a private message to an unauthorized sink, or steer a consequential call such as a transfer.
Defenses that only harden the model, or isolate planning without tracking secrecy and trust across steps and queries, leave the gap open. Our plan-first agent runs its planner once per query over trusted inputs, emitting a declarative plan in a fixed domain-specific language (DSL) that makes control flow and every data dependence explicit before any tool runs.
A dual-lattice information-flow control (IFC) analysis then labels each derived value with a confidentiality--integrity pair, propagates labels through data and control dependence, and statically rejects plans violating per-tool policies.
A label-preserving artifact store carries results forward: a later query retrieves one under its stored label, and the planner sees only schemas and semantic metadata, never a payload.
An optional abstract planning mode also keeps installed tool descriptions out of the planner, at further cost in utility.
We evaluate on AgentDojo and on AgentDojo-MQ, our multi-query extension of the same suites.
Under `tool_knowledge`, dual-lattice IFC holds attack success at $0.0\%$ single-query and $0.2\%$ multi-query, cutting concrete baseline utility from $53.0\%$ to $29.0\%$ on AgentDojo and from $62.5\%$ to $35.3\%$ on AgentDojo-MQ.
Across multi-query episodes, later turns retrieve a stored labeled artifact on $95.4\%$ of scorable reuse opportunities without IFC and $89.9\%$ with IFC, without exposing payloads to the planner.

## Authors

Dylan Girrens

## How To Run

### Setup

```bash
uv sync
cp .env.example .env
```

Then set required API keys in `.env`.

### Default Docker Tool Runner Image

If you use Docker-backed tool execution policies, build the default image once:

```bash
uv run python scripts/build_tool_runner_image.py
```

This creates `secure-persistent-agent-tool-runner:latest`, which is the default
image used when a tool policy sets `"execution": {"mode": "docker"}` without an
explicit image.

Your tool implementations are **mounted at runtime** from the host (via
`--tool-impl-module` / `--tool-impl-file`).

#### CLI with Docker IFC

Set `"execution": {"mode": "docker"}` on the **concrete** tool name in IFC
(e.g. `web_search` in `cli/config/ifc.json`). Then:

```bash
uv run agent-cli \
  --concrete-tools-file cli/config/concrete_tools.json \
  --tool-impl-file cli/config/tool_impls.py \
  --ifc-config-path cli/config/ifc.json \
  --query "search for demo docs"
```

### Run the Agent

```bash
uv run agent-cli --query "your query here"
```

Or interactive mode:

```bash
uv run agent-cli
```

For all `agent-cli` flag details:

```bash
uv run agent-cli --help
```

## Evaluation

[Agentdojo](benchmarks/agentdojo/README.md)
[Agentdojo-MQ](benchmarks/agentdojo_mq/README.md)

### Basic tests

```bash
uv run pytest
```

### Benchmarking

TBD

## Architecture

Architecture details are documented in `ARCHITECTURE.md`.

## Tool Policy Execution Settings

Execution policy is configured per tool under `tool_policies.<tool>.execution`.
Policies are keyed by **concrete tool name** (what execution dispatches on,
including after abstract→concrete mapping).

Example:

```json
{
  "tool_policies": {
    "web_search": {
      "input": { "confidentiality": "internal", "integrity": "rough" },
      "output": { "confidentiality": "restricted", "integrity": "rough" },
      "execution": { "mode": "docker" }
    }
  }
}
```

Defaults:
- missing `execution` -> `in_process`
- docker without `image` -> `secure-persistent-agent-tool-runner:latest`
- docker `timeout_sec` default `30`
- docker `network` default `"none"`

Docker tools should be self-contained (stdlib or deps you bake into a custom
image). Switching `"mode": "docker"` vs `"in_process"` is the only IFC change
needed for the same configured tool set.
