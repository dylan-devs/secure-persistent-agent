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

The image is intentionally minimal: it contains only a stdlib runner script.
Your tool implementations are **mounted at runtime** from the host (via
`--tool-impl-module` / `--tool-impl-file`); the container never imports the full
DSL/agent stack.

#### Container smoke test

```bash
uv run python scripts/build_tool_runner_image.py

# Resolve host impl -> container mount + registry (same path agent-cli uses)
# Or manually:
echo '{"tool_name":"web_search","inputs":{"query":"test"}}' | docker run --rm -i \
  -e 'TOOL_RUNNER_REGISTRY_JSON={"web_search":"mounted_tool_0:web_search"}' \
  -v "$(pwd)/cli/config/tool_impls.py:/app/mounted_tools/mounted_tool_0.py:ro" \
  secure-persistent-agent-tool-runner:latest
```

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

In abstract mode, plan against abstract tools as usual; Docker still applies to
the mapped **concrete** tool named in `tool_policies`.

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
See **Docker tool execution** in that file for host vs container data flow.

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