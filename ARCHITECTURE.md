# Architecture

SPA is a plan-first LLM agent: the planner emits a complete JSON plan, a dual-lattice information-flow control (IFC) checker verifies the plan before any tool runs, and a DSL runtime executes the steps. Execution results are stored as labeled artifacts; later planning sees semantic metadata, not payload values.

## Repository layout

```
spa/
├── agent/          # orchestration: Agent, planner, mapping, persistence, LLM adapters
├── dsl/            # plan parse/validate, IFC, PlanExecutor, tool registry
├── tool_runner/    # stdlib-only Docker entrypoint (no agent/dsl imports)
├── cli/            # agent-cli, seed/dump helpers, default configs
├── benchmarks/     # AgentDojo and AgentDojo-MQ evaluation harnesses
├── paper/          # paper sources, prompts, published charts
└── scripts/        # Docker image build and other utilities
```

Default IFC and tool config live in [`cli/config/`](cli/config/).

## Runtime layers

CLI constructs an `Agent` and calls `Agent.run(query)`. The agent asks the planner for a JSON plan, then `AgentExecutor` hands that plan to `DSLRuntime`. The runtime verifies IFC, executes steps, and returns display outputs plus artifacts for persistence.

```mermaid
graph TD
    CLI["cli/"] --> Agent["agent/"]
    Agent --> Planner["DSLPlanner"]
    Agent --> Executor["AgentExecutor"]
    Executor --> Runtime["dsl/"]
    Runtime --> IFC["IFC verifier"]
    Runtime --> Tools["tool implementations"]
```

## Planning modes

- **Concrete:** the planner sees real tool schemas and emits steps that name those tools.
- **Abstract:** an LLM first proposes ideal tool schemas for the query; a mapper (embeddings plus a pairwise LLM call) binds each referenced abstract tool to a concrete implementation with sandboxed Python input/output mappings. The planner never sees concrete tool documents. IFC and Docker policies still key off **concrete** tool names.

## Plan DSL

The planner may only emit these step types (see [`dsl/parser.py`](dsl/parser.py) and [`dsl/validator.py`](dsl/validator.py)):

| Step | Role |
|------|------|
| `retrieve` | Load a persisted artifact into a variable |
| `tool` | Call a named tool |
| `q-llm` | Call a schema-constrained quarantined LLM |
| `display` | Emit values to the user-visible output list |
| `condition` | Branch on a predicate |
| `loop` | Iterate a collection |

Variable references use `{"var": "name"}` or `{"attr": {"var": "name", "path": [...]}}`. Bare strings are literals.

## Information-flow control

Implemented in [`dsl/ifc/`](dsl/ifc/). Labels have two independent lattices:

- **Confidentiality** (higher = more secret): join is least upper bound (taint stays tainted).
- **Integrity** (higher = more trusted): join uses meet on integrity (the weaker source wins).

Each tool has an input/output policy. Before a tool step runs, the effective label of its inputs (joined with the program-counter label `pc`) must satisfy the policy. `pc` rises inside `condition` and `loop` so control dependence cannot bypass the policy. Display is a sink: refs that fail `display_policy` are rewritten to `"[REDACTED]"` rather than aborting the plan. Non-display violations block execution.

Example policies and lattice definitions: [`cli/config/ifc.json`](cli/config/ifc.json). `query_label` initializes `pc`.

## Persistence

[`agent/persistence/`](agent/persistence/) stores labeled artifacts after `tool` and `q-llm` steps. The planner receives metadata only (intent, output semantics, schema, references). Values are materialized at runtime via `retrieve` and remain subject to IFC.

## Tool execution backends

In-process and Docker run the same configured concrete tools. `tool_policies.<name>.execution.mode` selects the backend (`in_process` vs `docker`). The host mounts the implementation module into a minimal image ([`Dockerfile.tool-runner`](Dockerfile.tool-runner)); the container process is [`tool_runner/docker_tool_runner.py`](tool_runner/docker_tool_runner.py) (JSON stdin/stdout, no `dsl`/`agent` imports). Abstract plans still dispatch `registry.call(concrete_tool_name, ...)`.

## See also

- [README.md](README.md) — setup, CLI, tests, evaluation
- [benchmarks/agentdojo/README.md](benchmarks/agentdojo/README.md) — single-query eval
- [benchmarks/agentdojo_mq/README.md](benchmarks/agentdojo_mq/README.md) — multi-query eval
