# A Grammar-Constrained LLM Agent with Dual-Lattice Information Flow Control and Cross-Query Artifact Persistence

## Abstract

Large language model (LLM) agents that invoke external tools present a fundamental tension between capability and safety: the more autonomously an agent acts, the harder it becomes to reason about whether sensitive data flows to the wrong destination. This project presents **Secure Persistent Agent**, a research scaffold that addresses this tension through three interlocking mechanisms. First, the LLM is constrained to emit a **declarative JSON plan** over a fixed step grammar rather than arbitrary code, eliminating a large class of prompt-injection and code-execution risks. Second, every plan is subjected to a **dual-lattice Information Flow Control (IFC) static analysis** before any tool runs — formally checking confidentiality and integrity label flows against per-tool security policies. Third, tool outputs are stored in an **in-memory artifact store** whose values are hidden from future planner prompts; only semantic metadata is exposed, allowing the planner to reason about prior work without the LLM ever seeing raw sensitive outputs. An optional **abstract planning mode** further decouples the LLM from concrete tool interfaces by synthesising ideal tool schemas on-the-fly and mapping them to real implementations via embedding-based similarity search and LLM-generated, sandboxed Python adapter code.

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
