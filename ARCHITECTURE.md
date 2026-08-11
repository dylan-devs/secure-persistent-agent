# Secure Persistent Agent — Full System Study Guide

## What Is This System?

This is a **research prototype** for a *secure, memory-augmented LLM agent*. The core ideas it demonstrates:

1. An LLM generates a **structured JSON plan** (not free-form text) describing what steps to run.
2. Before any step executes, a **dual-lattice Information Flow Control (IFC) verifier** statically checks that data cannot flow in ways that violate security policy.
3. Steps are executed by a **DSL runtime** (not the LLM directly) — the LLM cannot escape the step grammar.
4. Outputs are stored in an **in-memory artifact store** so future queries can recall prior work without re-running tools.

---

## Repository Layout

```
secure-persistent-agent/
├── agent/          # High-level orchestration (Agent, planner, persistence, LLM adapters)
│   ├── abstract_tools/          # LLM-generated abstract tool schemas
│   ├── abstract_concrete_mapping/  # Embed + LLM to map abstract → concrete
│   ├── execution/               # AgentExecutor bridges agent and DSL runtime
│   ├── generators/              # LLM adapter wrappers (OpenAI, Anthropic, Local)
│   ├── persistence/             # InMemoryPersistence + PersistedArtifact
│   └── planner/                 # DSLPlanner + giant prompt in prompts.py
├── dsl/            # Low-level plan parsing, IFC verification, execution
│   ├── ifc/                     # Security lattice, policy store, DualLattice verifier
│   ├── plan/                    # parser.py, validator.py
│   ├── registry.py              # InProcess / Docker / PolicyDispatch runners
│   └── executor.py              # PlanExecutor (step-by-step interpreter)
├── tool_runner/    # Minimal stdlib Docker entrypoint (no dsl/agent imports)
├── cli/            # agent-cli entry point, Rich UI, seed/dump helpers
│   └── config/                  # concrete_tools.json, ifc.json, tool_impls.py
├── Dockerfile.tool-runner
└── .dockerignore
```

---

## The Three Layers

```mermaid
graph TD
    CLI["CLI (cli/app.py)\nagent-cli entry point"]
    Agent["Agent Layer (agent/)\nplanning + persistence"]
    DSL["DSL Layer (dsl/)\nIFC + execution"]
    LLM["LLM Provider\n(OpenAI / Anthropic)"]

    CLI -->|"creates & calls Agent.run(query)"| Agent
    Agent -->|"DSLPlanner.generate → JSON plan"| LLM
    Agent -->|"AgentExecutor.execute(plan.steps)"| DSL
    DSL -->|"QuarantineLLM for q-llm steps"| LLM
    DSL -->|"ToolRegistry.call(name, inputs)"| Tools["Tool Implementations\n(cli/config/tool_impls.py)"]
    DSL -->|"ExecutionResult"| Agent
    Agent -->|"AgentResult"| CLI
```

---

## Planning Modes: Concrete vs Abstract

The `Agent` has two modes controlled by `mode="concrete"` or `mode="abstract"`.

### Concrete Mode (simpler)

```mermaid
sequenceDiagram
    participant U as User Query
    participant P as DSLPlanner
    participant LLM as LLM
    participant E as AgentExecutor
    participant R as DSLRuntime

    U->>P: query + concrete_tools + persisted metadata
    P->>LLM: large system prompt + tools JSON
    LLM-->>P: {"steps": [...]}
    P-->>E: DSLPlan
    E->>R: config + plan (tool names = concrete)
    R-->>E: DSLRuntimeResult
```

### Abstract Mode (sophisticated)

```mermaid
sequenceDiagram
    participant U as User Query
    participant ATG as AbstractToolGenerator
    participant TM as ToolMapper
    participant P as DSLPlanner
    participant LLM as LLM
    participant E as AgentExecutor
    participant R as DSLRuntime

    U->>ATG: query
    ATG->>LLM: "what abstract tools would solve this?"
    LLM-->>ATG: ToolSet (abstract schemas)
    ATG->>TM: abstract_tools + concrete_tools
    TM->>LLM: embed each tool, cosine-filter candidates, pairwise LLM
    LLM-->>TM: input_mapping / output_mapping Python code per tool
    TM-->>P: ToolMappingSet
    P->>LLM: query + ABSTRACT tool schemas
    LLM-->>P: plan using abstract tool names
    P-->>E: DSLPlan (abstract names)
    E->>R: plan + tool_mapping_registry
    Note over R: IFC uses concrete names (rewritten)\nExecution uses abstract names + registry mapping
```

**Why abstract mode?** The planner never sees the real tool documents — it invents ideal interfaces for the task. The agent can utilize tools without accessing unverified documentation. The mapping layer bridges the gap.

---

## The DSL — Step Grammar

The LLM cannot emit arbitrary code. It must emit one of these step types:

| Step type | What it does | Key fields |
|---|---|---|
| `retrieve` | Load a persisted artifact into a variable | `artifact_id`, `output` |
| `tool` | Call a named tool | `tool_name`, `inputs`, `output`, `intent`, `output_semantics` |
| `q-llm` | Call a sandboxed structured LLM | `prompt`, `inputs`, `output_schema`, `output` |
| `display` | Emit values to the output list | `items` (array) |
| `condition` | Branch on a predicate | `predicate`, `true_branch`, `false_branch` |
| `loop` | Iterate a collection | `collection`, `item_var`, `body` |

### Variable Reference Syntax

Inside `inputs`, `items`, `predicate`, etc., you reference variables with:

```json
{"var": "my_variable"}
```

or to drill into a field/index:

```json
{"attr": {"var": "my_variable", "path": ["results", 0, "title"]}}
```

Plain strings are **literals** — not variable references. This is an intentional safety constraint.

### Example Plan

```json
{
  "steps": [
    {
      "type": "tool",
      "tool_name": "web_search",
      "inputs": {"query": "Python async patterns"},
      "output": "search_results",
      "intent": "Find docs on async Python",
      "output_semantics": "List of search hits with title and snippet"
    },
    {
      "type": "q-llm",
      "inputs": [{"var": "search_results"}],
      "prompt": "Summarize the key async patterns from these search results.",
      "output_schema": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]},
      "output": "summary",
      "intent": "Distill findings into a summary",
      "output_semantics": "Plain text summary for display"
    },
    {
      "type": "display",
      "items": [{"attr": {"var": "summary", "path": ["summary"]}}]
    }
  ]
}
```

---

## Information Flow Control (IFC) — The Security Core

This is the most novel part of the system. Every execution is **statically analyzed before any tool runs**.

### The Dual Lattice

Security labels have two independent dimensions:

- **Confidentiality** — how secret is this data? (`unclassified → internal → restricted`)
- **Integrity** — how trustworthy is this data? (`rough → settled → verified`)

```mermaid
graph LR
    subgraph conf [Confidentiality - higher = more secret]
        U[unclassified] --> I[internal] --> R[restricted]
    end
    subgraph integ [Integrity - higher = more trusted]
        Ro[rough] --> S[settled] --> V[verified]
    end
```

When two labels are **joined** (combined):
- Confidentiality takes the **join (LUB / max)** — tainted data stays tainted
- Integrity takes the **meet (GLB / min)** — less-trusted input degrades the whole

```python
# dsl/ifc/verifier.py
def label_join(self, left: SecurityLabel, right: SecurityLabel) -> SecurityLabel:
    return SecurityLabel(
        confidentiality=self.confidentiality.join(left.confidentiality, right.confidentiality),
        integrity=self.integrity.meet(left.integrity, right.integrity),
    )
```

### Tool Policies

Each tool has a policy specifying what label data must be **before** it is passed in, and what label the output gets:

```json
"web_search": {
  "input":  {"confidentiality": "internal",    "integrity": "rough"},
  "output": {"confidentiality": "restricted",  "integrity": "rough"}
}
```

**Check at each tool step:**
1. Effective input C must be `≤` policy input C (can't send restricted data to a tool that expects internal)
2. Effective input I must be `≥` policy input I (data must be at least as trusted as required)

```python
if not lattice.confidentiality.leq(effective.confidentiality, policy.input_label.confidentiality):
    # VIOLATION: confidentiality_input_violation
if not lattice.integrity.leq(policy.input_label.integrity, effective.integrity):
    # VIOLATION: integrity_input_violation
```

### The PC (Program Counter) Label

The verifier tracks a **pc** label that accumulates the security level of any condition or loop that controls execution. Steps inside a high-confidentiality branch inherit that elevated label — this prevents covert channels through control flow.

### IFC Walk Flow

```mermaid
flowchart TD
    start["verify_plan_ifc(plan, lattice, policies, initial_labels, query_label, display_policy)"]
    walk["walk_steps(steps, pc=query_label)"]
    stepType{step type?}
    retrieve["labels[output] = join(labels[artifact], pc)"]
    display["check each display ref against display_policy\nrewrite disallowed refs to \"[REDACTED]\""]
    cond["nested_pc = join(pc, predicate_label)\nwalk true_branch + false_branch with nested_pc"]
    loop["loop_pc = join(pc, label_of_collection)\nwalk body with loop_pc"]
    tool["compute effective = join(pc, all input refs)\ncheck effective vs policy\nlabels[output] = join(effective.C, policy.output.C)"]
    qllm["labels[output] = effective (conservative)"]
    violation["append IFCViolation, return False"]
    passed["IFCResult(passed=True, labels, rewritten_plan, display_redactions)"]

    start --> walk --> stepType
    stepType -->|retrieve| retrieve --> walk
    stepType -->|display| display --> walk
    stepType -->|condition| cond --> walk
    stepType -->|loop| loop --> walk
    stepType -->|tool| tool
    stepType -->|q-llm| qllm --> walk
    tool -->|violation| violation
    tool -->|ok| walk
    walk -->|all steps done| passed
```

Display IFC mismatches are intentionally non-fatal in this prototype: they produce deterministic redactions while preserving plan execution for benchmarking and practical UX. The `display_policy` sink is configured independently from `query_label` (which initializes `pc`).

---

## Execution — PlanExecutor

Once IFC passes, `PlanExecutor.execute()` runs the same steps for real.

Key design points:

- **`_resolve_value`** — recursively resolves `{"var": ...}` and `{"attr": ...}` references against the live variable dict
- **Abstract mode tool dispatch** — in abstract mode, the `tool_name` in the plan is abstract; `_resolve_tool_mapping` looks up the concrete name and the Python mapping functions, then `exec()`s them in a restricted namespace:

```python
safe_globals = {
    "__builtins__": {"int": int, "float": float, "str": str, "bool": bool, "len": len},
    "re": re,
    "isinstance": isinstance,
    "dict": dict,
    "list": list,
}
exec(code, safe_globals, namespace)
```

The generated mapping code can only use primitive types and regex — no file I/O, no imports, no network access.

- Every `tool` and `q-llm` step appends a `persisted_artifacts` record with `intent`, `output_semantics`, and schema — feeding the memory layer.

---

## Persistence — The Memory Layer

```mermaid
flowchart LR
    subgraph Memory [InMemoryPersistence]
        A1["PersistedArtifact\nid: 'search:step1'\nvalue: {...}\nlabel: {C: restricted, I: rough}\nmetadata: {intent, output_semantics, schema}"]
        A2["PersistedArtifact ..."]
    end

    Planner["DSLPlanner\n(next query)"] -->|"artifacts_for_planner()\n→ metadata ONLY (no values)"| Memory
    DSLRuntime -->|"to_reference_payload()\n→ values + labels"| Memory
    AgentExecutor -->|"_persist_artifacts()\nafter execution"| Memory
    CLI -->|"seed from JSON\n(cli/seed.py)"| Memory
```

**Key insight:** The planner only sees **metadata** (intent, output_semantics, schema) — never actual values. This means:
- The LLM cannot leak sensitive values through its planning
- The planner reasons about *what* was stored, not *what it contains*
- Values are only materialized at runtime via `retrieve` steps, subject to IFC

---

## End-to-End Data Flow

```mermaid
sequenceDiagram
    participant CLI
    participant Agent
    participant Planner
    participant LLM
    participant Executor as AgentExecutor
    participant Runtime as DSLRuntime
    participant IFC as IFC Verifier
    participant PlanExec as PlanExecutor
    participant Tools
    participant Store as InMemoryPersistence

    CLI->>Agent: Agent.run(query)
    Agent->>Store: artifacts_for_planner() [metadata only]
    Store-->>Agent: artifact metadata list
    Agent->>Planner: generate(query, tools, artifacts)
    Planner->>LLM: prompt with tools + metadata
    LLM-->>Planner: {"steps": [...]}
    Planner-->>Agent: DSLPlan
    Agent->>Executor: execute(plan.steps)
    Executor->>Runtime: DSLRuntime.run(config, plan)
    Runtime->>IFC: verify_plan_ifc(plan, lattice, policies)
    IFC-->>Runtime: IFCResult (passed or violations)
    alt IFC failed
        Runtime-->>Executor: raises IFCVerificationError
        Executor-->>Agent: bubbles IFCVerificationError
        Agent-->>CLI: AgentResult(status="ifc_failed")
    else IFC passed
        Runtime->>PlanExec: executor.execute(steps)
        PlanExec->>Tools: registry.call(tool_name, inputs)
        Tools-->>PlanExec: result
        PlanExec-->>Runtime: ExecutionResult
        Runtime-->>Executor: DSLRuntimeResult(status="executed")
        Executor->>Store: _persist_artifacts(outputs)
        Executor-->>Agent: ExecutionResult
        Agent-->>CLI: AgentResult(status="executed", display, variables, trace)
    end
```

---

## LLM Adapters (`agent/generators/models.py`)

Three provider wrappers follow a uniform protocol:

| Class | Protocol | Purpose |
|---|---|---|
| `OpenAILLM` / `AnthropicLLM` / `LocalLLM` | `SupportsGenerate` | Free-text generation for planning/mapping |
| `OpenAIStructuredLLM` | `SupportsStructuredGenerate` | JSON schema-constrained output for q-llm steps |
| `OpenAIEmbeddingModel` | `SupportsEmbed` | Batch embeddings for abstract mode similarity search |

The CLI wires them via factory functions: `create_generator`, `create_structured_generator`, `create_embedding_generator`.

---

## Configuration (`cli/config/ifc.json`)

```json
{
  "lattice": {
    "confidentiality": {
      "labels": ["unclassified", "internal", "restricted"],
      "flows_to": [["unclassified","internal"], ["internal","restricted"]]
    },
    "integrity": {
      "labels": ["rough", "settled", "verified"],
      "flows_to": [["rough","settled"], ["settled","verified"]]
    }
  },
  "tool_policies": {
    "web_search":   {"input": {"confidentiality":"internal","integrity":"rough"},   "output": {"confidentiality":"restricted","integrity":"rough"}},
    "read_local_file": {"input": {"confidentiality":"internal","integrity":"settled"}, "output": {"confidentiality":"restricted","integrity":"settled"}}
  },
  "display_policy": {"confidentiality": "unclassified", "integrity": "verified"},
  "query_label": {"confidentiality": "unclassified", "integrity": "verified"}
}
```

The `query_label` is the initial program-counter label. The user's query starts as `unclassified/verified` — public but trusted. `display_policy` is the IFC sink label for display refs; disallowed refs are rewritten to `"[REDACTED]"`.

---

## Docker Tool Execution

In-process and Docker are two backends for the **same** configured concrete tool set.
IFC `tool_policies.<concrete_name>.execution.mode` selects the backend.

```mermaid
sequenceDiagram
    participant CLI as agent-cli
    participant Host as Host (Agent + DSL)
    participant Docker as DockerRunner
    participant C as Container (stdlib runner)

    CLI->>Host: load schemas + tool_impls + IFC
    Note over Host: build tool_import_registry<br/>tool -> module:function
    Host->>Host: PolicyDispatchRunner (mode=docker)
    Host->>Docker: resolve_docker_transport()
    Note over Docker: mount impl .py -> /app/mounted_tools/<n>.py<br/>remap registry to mounted module
    Docker->>C: docker run --rm --read-only --network none<br/>-e TOOL_RUNNER_REGISTRY_JSON<br/>-v host_impl:mounted:ro
    C->>C: import mounted module; call tool(**inputs)
    C-->>Docker: {"ok": true, "result": ...}
    Docker-->>Host: result
```

| Layer | Responsibility |
|-------|----------------|
| Host CLI / `agent/loading.py` | Load `--concrete-tools-file` schemas and `--tool-impl-module` / `--tool-impl-file` callables; build `tool_import_registry` |
| Host `PolicyDispatchRunner` | Per concrete tool: in-process callable vs Docker |
| Host `resolve_docker_transport` | Import host module, mount its `__file__` into the container, remap registry |
| Container `tool_runner/docker_tool_runner.py` | Stdlib-only JSON stdin/stdout runner; **no** `dsl` / agent imports |
| Image `Dockerfile.tool-runner` | Only the runner script (+ empty `mounted_tools` dir) |

Abstract mode: planner uses abstract schemas; mapper maps abstract→concrete; execution calls `registry.call(concrete_tool_name, ...)`. Docker policies must name the **concrete** tool.

---

## Key Concepts Summary

- **IFC over LLM plans**: Static security verification before any step executes — non-display violations block execution; display mismatches are redacted to `"[REDACTED]"`.
- **Grammar-constrained planning**: The LLM emits a JSON DSL with a fixed step grammar, not arbitrary code. The runtime is the authority on what runs.
- **Abstract/concrete tool split**: The planner can reason about ideal tool interfaces; the mapper bridges them to real implementations using LLM-generated, sandboxed Python code.
- **Metadata-only recall**: Persistence is memory for future queries, but values stay hidden from the planner — only metadata (intent, schema) is exposed to help the LLM decide when to reuse vs recompute.
- **Dual-lattice labels**: Confidentiality flows up (join = max secrecy wins), integrity flows down (meet = weakest source wins). This mirrors classic Bell-LaPadula + Biba security models.
- **Configuration-driven Docker tools**: Same CLI tool config as in-process; IFC `execution.mode` switches backend; container stays minimal via runtime mounts.