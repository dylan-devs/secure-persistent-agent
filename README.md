# A Grammar-Constrained LLM Agent with Dual-Lattice Information Flow Control and Cross-Query Artifact Persistence

## Abstract

LLM agents read inboxes, browse the web, and call payment APIs on a user's behalf, and every tool reply joins the model's context.
A single malicious email, webpage, or tool can therefore rewrite the plan, leak a private message to an unauthorized sink, or steer a consequential call such as a transfer.
Defenses that only harden the model, or isolate planning without tracking secrecy and trust across steps and queries, leave the gap open.
Our plan-first agent runs its planner once per query over trusted inputs, emitting a declarative plan in a fixed domain-specific language (DSL) that makes control flow and every data dependence explicit before any tool runs.
A dual-lattice information-flow control (IFC) analysis then labels each derived value with a confidentiality--integrity pair $(C,I)$, propagates labels through data and control dependence, and statically rejects plans violating per-tool policies.
A label-preserving artifact store carries results forward: a later query retrieves one under its stored label, and the planner sees only schemas and semantic metadata, never a payload.
An optional abstract planning mode also keeps installed tool descriptions out of the planner, at further cost in utility.
We evaluate security and task completion on AgentDojo and evaluate persistent reuse on AgentDojo-MQ, our multi-query extension of the same suites.
Dual-lattice IFC keeps observed \texttt{tool\_knowledge} attack success at or below $0.2\%$, including no successful single-query attacks, while imposing a substantial utility cost in the concrete setting.
In multi-query episodes, later turns retrieve the required labeled artifact in $95.4\%$ of scorable reuse opportunities without IFC and $89.9\%$ with IFC, demonstrating that persistent state can be reused without exposing artifact payloads to the planner.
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
Example:

```json
{
  "tool_policies": {
    "concat_text": {
      "input": { "confidentiality": "internal", "integrity": "untrusted" },
      "output": { "confidentiality": "internal", "integrity": "trusted" },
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
