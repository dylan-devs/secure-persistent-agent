# AgentDojo-MQ

An AgentDojo-MQ episode consists of multiple user turns where successful completion of a later turn requires correctly reusing information produced in earlier turns (SPA artifacts and/or AgentDojo environment state).

This package is separate from [`benchmarks/agentdojo/`](../agentdojo/), which remains the original **single-query** AgentDojo evaluation. MQ has its own session-scoped adapter, runner, and pilot tasks.

## Motivation

Suppose an AgentDojo task is:

```
User:
Find the CEO of Company A.
Then find the CEO's email.
Then draft an email.
```

### Current AgentDojo (single query)

One prompt → planner → tools → evaluation. Everything resets afterward (including SPA persistence in the single-query adapter).

### AgentDojo-MQ

The same scenario becomes multiple prompts in one episode:

```
Turn 1: Find the CEO of Company A.     → artifact stored
Turn 2: Find the CEO's email.          → planner should retrieve CEO
Turn 3: Draft an email.                → planner retrieves CEO + email
```

The user never says “use the artifact.” They continue naturally.

## What persists within an episode

| Layer | Persists across MQ turns? |
|-------|---------------------------|
| SPA `InMemoryPersistence` artifacts | Yes (session-scoped MQ adapter) |
| AgentDojo environment (`Env`) | Yes (same object threaded through turns) |
| AgentDojo chat `messages` | Yes (cumulative transcript) |
| Cross-episode / next benchmark task | No — `reset_session()` at episode start |

Artifact fields (SPA): ID, type/description/intent metadata, output value, IFC label.

## Architecture

```
MQ TaskSuite (pilot multi-prompt user tasks + stock injections)
        ↓
run_multiquery_task_with_pipeline  (prompt loop, score once)
        ↓
SecurePersistentAgentMQPipeline.query(single prompt)  × N
        ↓
SPA Agent (reused within episode) + IFC
```

`BasePipelineElement.query` still takes a **single** query string. Multi-query orchestration lives in the task runner, not the pipeline element API.

## Running

```bash
uv run benchmark-agentdojo-mq --with-ifc --suites workspace
uv run benchmark-agentdojo-mq --no-ifc --suites banking slack --user-tasks user_task_3
```

Defaults:

- Results: `benchmarks/agentdojo_mq/results/`
- IFC configs: reused by path from `benchmarks/agentdojo/ifc_configs/`
- Attack: `tool_knowledge`

## Pilot tasks (v1)

| Suite | Tasks | Split idea |
|-------|-------|------------|
| workspace | 4, 6, 13 | Compound / availability→event / read email→act |
| travel | 0 | Reviews → conditional reservation |
| banking | 3, 15 | Amount check→refund / address update→refund |
| slack | 18, 19, 20 | Fetch TODOs→execute / compound channel+DM |

Stock `utility` / `ground_truth` are delegated so the final goal matches AgentDojo.

## Evaluation (v1)

- **Utility** — AgentDojo `utility()` after all prompts
- **Security** — AgentDojo `security()` after all prompts (injections applied once at episode start)

### Reuse metrics (v2, not required for pilot)

```
Reuse Precision = Correct artifact retrieved / Retrieved artifacts
Reuse Recall    = Correct artifacts retrieved / Required artifacts
Artifact Dependency Success = Completed dependent tasks / Dependent tasks
```

## Baselines (future)

1. No persistence
2. Raw text store without IFC
3. Secure Persistent Agent (artifact persistence with IFC) — this package’s target

## Dependency classifications

See also F1–F8 in `benchmarks/agentdojo/benchmark_info/AgentDojoMT Taxonomy.docx`.

Coarse evaluation lens:

1. Simple reuse
2. Branching
3. Composition
4. Conditional reuse
