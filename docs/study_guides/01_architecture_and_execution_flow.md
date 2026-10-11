# Architecture and execution flow

Related: [index](README.md), [agent](02_agent_orchestration_and_planning.md), [IFC](04_information_flow_control.md), [MQ execution](12_multi_query_episode_execution.md).

## The implementation's organizing idea

Secure Persistent Agent (SPA) separates **choosing a program** from **executing that program on potentially hostile data**. A planning model returns a complete JSON DSL plan. The runtime checks the plan's structure and propagates labels through every represented data/control dependency before invoking the plan's concrete tools. The interpreter then follows the checked plan; it does not send each tool result back to the planner for a new choice of action.

This arrangement still allows data-dependent behavior: the plan can project fields, call a quarantined LLM, branch, and loop. Those mechanisms were selected before tool outputs arrived. The q-LLM can interpret those outputs, but its output remains labeled with their influence. Later queries can retrieve prior results while the default planner sees their metadata instead of their values.

This is the actual architecture of the SPA path. The separate ReAct benchmark baseline *does* alternate model decisions and tool results. It must not be used to describe `Agent.run`.

## Layer map

| Layer | Main abstractions | Responsibility |
|---|---|---|
| Entry/integration | `cli.app`, SQ/MQ pipeline adapters | Construct models, tools, policies, and sessions; present or score output. |
| Agent | `Agent`, `DSLPlanner`, `AbstractToolGenerator`, `ToolMapper` | Generate a plan and optional abstract-to-concrete mappings; manage query history. |
| Execution bridge | `AgentExecutor` | Serialize runtime configuration, provide callables, persist successful output artifacts. |
| Language | `DSLPlan`, `PlanStep`, parser, validator | Normalize IDs/nesting and check reference/scope rules. |
| Security | `Lattice`, `DualLattice`, `verify_plan_ifc` | Compute labels, reject forbidden tool inputs, rewrite forbidden display values. |
| Interpreter | `PlanExecutor` | Materialize references, evaluate predicates, call tools/q-LLM, build traces. |
| Tool dispatch | `ToolRegistry`, `PolicyDispatchRunner` | Invoke in-process callables or a per-call Docker container. |
| Memory | `InMemoryPersistence`, `ReferenceStore` | Session artifact storage and runtime reference lookup. |
| Benchmark construction | graph specs, `segment`, `phrase`, `emit_tasks` | Convert stock tasks into multi-turn task classes. |
| Benchmark analysis | `reuse`, metric aggregation, plotting scripts | Calculate measurements from plans, artifacts, transcripts, and saved logs. |

Source entry points: [agent/agent.py:Agent](<C:/agents/secure-persistent-agent/agent/agent.py:78>), [agent/execution/executor.py:AgentExecutor](<C:/agents/secure-persistent-agent/agent/execution/executor.py:22>), [dsl/runtime.py:DSLRuntime](<C:/agents/secure-persistent-agent/dsl/runtime.py:21>), [dsl/executor.py:PlanExecutor](<C:/agents/secure-persistent-agent/dsl/executor.py:120>).

```mermaid
flowchart TD
    U[User query] --> A[Agent.run: begin query]
    A --> M{Planning mode}
    M -->|concrete| P[Planner sees concrete schemas]
    M -->|abstract| S[Synthesize abstract schemas]
    S --> PA[Planner sees abstract schemas]
    PA --> MAP[Map referenced abstract tools]
    P --> E[AgentExecutor]
    MAP --> E
    E --> C[Load config; parse and validate plan]
    C --> I[Static IFC verification]
    I -->|failure| F[Typed failure result]
    I -->|pass and display rewrites| X[PlanExecutor]
    X --> T[Tool registry or q-LLM]
    T --> X
    X --> R[Runtime result: variables, display, trace, artifact descriptors]
    R --> STORE[Persist labeled tool and q-LLM outputs]
    STORE --> OUT[AgentResult; finish query]
    F --> OUT
    STORE --> META[Metadata and prior query history for next query]
    META --> A
```

## A complete concrete-mode query

1. `Agent.run(query)` calls `persistence.begin_query`. It allocates `q1`, `q2`, etc., and records a pending query. An existing pending query is rejected.
2. `_plan_concrete` gives the planner tool schemas, current query, completed prior queries, and artifact summaries. Values are omitted unless the explicit open-memory option is set.
3. `DSLPlanner.generate` builds developer/user prompts, calls `model.generate`, parses the first JSON object, and calls `parse_plan`. It does not perform full runtime validation here.
4. `AgentExecutor.execute` builds a fresh `DSLRuntime`. Its configuration includes both schemas and IFC policies, artifact values/labels, planning mode, mapping code, tool import paths, and execution backends. Real host callables are separately passed as an override.
5. `DSLRuntime.run` loads configuration, reparses the serialized plan, validates scope, constructs both lattices and reference store, and calls `verify_plan_ifc` with the query label as initial program counter.
6. If IFC passes, the runtime constructs the tool registry and interpreter. Display rewrites are applied to the execution plan.
7. `PlanExecutor.execute` runs sequentially, except that represented branches select one branch and loops repeat a body. Tools and q-LLM outputs are assigned to the variable dictionary; displays collect resolved batches.
8. The runtime returns the enclosing-scope label map and variables, display batches, artifact descriptors, per-step output labels, and trace. The execution bridge stores each descriptor's captured value with the label of its producing step from `IFCResult.step_output_labels`.
9. `Agent.run` returns an `AgentResult`. Its `finally` block completes the query history even on ordinary failure paths.

The query history, artifact store, external environment, and local variable dictionary are four different state spaces. Only the first two are directly owned by `Agent` persistence. Benchmark tools close over the environment; local variables begin fresh for each runtime execution.

## Abstract mode: two views of one plan

The actual order is **abstract synthesis → abstract planning → mapping of referenced tools → execution**. This matters because unused synthesized tools require no mapping. A recursive tool-name collector includes tools in both branches and loop bodies.

The runtime uses an IFC copy of the plan with abstract names replaced by concrete names. Security policies are keyed by concrete names. The execution plan retains abstract names so `PlanExecutor` can validate the abstract contract and apply mapping code. Only display rewrites are merged from the IFC copy into the original abstract plan. Thus security and interpretation share control/data structure but see different tool-name namespaces.

Sources: [agent/agent.py:Agent._plan_abstract](<C:/agents/secure-persistent-agent/agent/agent.py:316>), [dsl/runtime.py:DSLRuntime._rewrite_tool_names](<C:/agents/secure-persistent-agent/dsl/runtime.py:62>), [dsl/runtime.py:DSLRuntime._merge_display_rewrites](<C:/agents/secure-persistent-agent/dsl/runtime.py:56>). Study the schema/mapping pipeline in [guide 7](07_abstract_tools_and_concrete_mapping.md).

## Worked cross-query example

Assume a tool `read_file` returns a bill, and policy labels are `(classified, untrusted)`. Query 1 asks to read it. The plan may contain a tool output `bill` with step ID `read0001`; execution stores the artifact `bill:read0001`, a value such as `{"result":"Pay recipient X amount 40"}`, and metadata saying it is a bill.

Query 2 asks to pay that bill. The default planner knows the artifact's reference, schema, intent, output semantics, and producing query; it does not see recipient X or amount 40. It can generate a retrieve followed by q-LLM extraction and a payment call.

At verification time:

- `retrieve bill:read0001 → previous_bill` carries `(classified, untrusted)` into the new plan.
- q-LLM extraction inherits `(classified, untrusted)`; structured JSON does not upgrade trust.
- A payment tool requiring trusted input rejects these arguments.
- Because verification precedes the entire interpreter, even the retrieve/q-LLM in query 2 do not execute once that forbidden payment is found.

Under the permissive single-label configuration used for `--no-ifc`, the same structural execution path remains, but the labels collapse to one allowable value and this policy distinction disappears. Under open-memory planning, copied payload values can become literals and escape represented reference dependencies; that is an ablation, not the default isolation design.

## Guarantees and their boundaries

The code enforces the represented tool-input flows before execution. It does not establish transactional execution, rollback, durable storage, semantic correctness of generated mappings, full Python sandboxing, or complete noninterference. A later runtime schema/attribute/tool failure can follow earlier side effects. Traces and diagnostic output can contain values beyond the explicit display sink. See [guide 14](14_tests_limitations_and_defense_preparation.md) for the implementation's enforcement boundaries.

Policy configuration is trusted: output labels classify the tool as a whole, not fields or individual returned values. A q-LLM has no registered tool access, but its structured generation request sends its inputs to its configured model provider. The IFC verifier does not model that provider request as a separately constrained sink.

## Benchmark execution and construction are separate lifecycles

The single-query adapter creates a new `Agent` for each `query()`. The MQ adapter creates one session agent and rebinds its tool wrappers across turns. The MQ runner resets the session at episode start, shares the runtime/environment/transcript, and scores once using all assistant text, all reconstructed tool calls, and the final environment.

The multi-query task prompts were produced earlier by an offline construction pipeline:

```mermaid
flowchart LR
    G[Hand-authored graph specs] --> B[Deterministic TurnBrief]
    B --> L[LLM phrasing]
    L --> J[Generated prompt JSON]
    J --> PY[Generated task classes]
    PY --> SU[MQ suite with stock tools and injection tasks]
    SU --> EP[Episode runner]
    EP --> LOG[Trial logs and summaries]
    LOG --> AN[Utility, ASR, and reuse analysis]
```

Logical graph nodes never directly allocate agent artifacts. The agent chooses its own tools, variables, q-LLM steps, and references for each user turn.

## Key Takeaways and Questions

Remember the ordering: planning, parse/validate, IFC, interpretation, successful artifact persistence. The default planner has metadata memory; the interpreter has payload access. Abstract mode changes the naming/contracts seen by planning and execution, while policy lookup remains concrete.

**Does plan-first mean there is no data-dependent execution?** No. Conditions, loops, references, and q-LLM transformations operate on runtime data. Their structure is in the plan checked before tools run.

**Why are tools not run while the planner constructs the program?** `DSLPlanner.generate` only generates/parses a plan. Tool calls occur later through `PlanExecutor` after `DSLRuntime` verifies the entire represented plan.

**What survives into the next query?** Successfully persisted labeled tool/q-LLM outputs and completed query records. Local variables do not become next-query variables automatically; the next plan must retrieve an artifact.

**Can execution fail after a side effect even though IFC passed?** Yes. IFC checks labels, not all runtime values or downstream schemas. The interpreter does not roll back an earlier tool call when a later step fails.

**Is the README architecture description itself authoritative?** No. For example, an existing abstract-mode description suggests mapping before planning, whereas `_plan_abstract` plans before selecting mappings. These guides follow the implementation.
