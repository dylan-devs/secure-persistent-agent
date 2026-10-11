# Tests, limitations, and defense preparation

This guide connects the design to its evidence. It distinguishes properties enforced on represented DSL flows from claims the implementation does not establish, and collects concrete counterexamples for technical discussion. The goal is to explain the current system accurately, including its assumptions.

## What was verified for this study

The repository's existing offline tests were run from the implementation checkout:

```powershell
uv run --no-sync python -m pytest -m "not live" -q
```

Initial study result on October 10, 2026: **242 passed, 2 deselected**, with one third-party Google GenAI deprecation warning. This includes preexisting working-tree additions in the analysis subsystem. No implementation files or tests were changed for the initial documentation study. A later recorded offline result is **275 passed, 2 live tests deselected**; see the [scope implementation note](../scope_security_fix.md). Tests and benchmark campaigns were not rerun for this documentation refresh.

Additional read-only-input, in-memory runtime probes were executed during the initial study to confirm observable redaction shape, shallow q-LLM validation, and the dictionary-label seeding mismatch described below. These probes used fake callables/model clients and did not contact providers or run attacks. They are reproduction evidence for these specific cases. Current branch/loop scope and output-provenance cases are covered by `agent/tests/test_scope_security.py`.

The graph corpus was also checked: 97 graph specifications and 97 generated user-task classes across workspace (40), Slack (21), travel (20), and banking (16). Every graph node appeared exactly once in its currently computed segmented turns. The turn distributions and worked examples are in [guide 10](10_benchmark_graphs_and_turn_segmentation.md). This corpus check does not prove correctness for arbitrary new graphs.

## Where existing tests provide evidence

| Area | Representative tests | What they exercise |
|---|---|---|
| Agent lifecycle | `agent/tests/test_agent.py` | Required implementations, modes, config loading, typed failures, query provenance, mapping used tools, open-memory prompts. |
| Planner/mapping | `test_planner_prompts.py`, `test_tool_mapper.py` | Prompt content, similarity threshold, zero-vector rejection, candidate failures/recovery, mapping registry. |
| Persistence/bridge | `test_persistence.py`, `test_execution.py` | Metadata-only summaries, query history, tool/q-LLM persistence, labels, abstract mapping. |
| Scope/provenance | `agent/tests/test_scope_security.py` | Branch-specific output labels and snapshots, nested local scopes, rejected loop shadowing/item reassignment, and subsequent-query redaction. |
| DSL | `dsl/tests/test_runtime.py`, attr-path/control-flow tests | Undefined references, positive branch/loop examples, schema/mapping failures, q-LLM and tool errors. |
| IFC display | `dsl/tests/test_display_redaction.py` | Allowed/disallowed references, nested structure, distinct sink policy, literals under secret control. |
| Dispatch/mapping globals | Registry/Docker/mapping tests | Runner selection, transport mounts, subprocess errors, practical helpers, unavailable `getattr`. |
| SQ/MQ integration | Adapter and runner tests | Transcript validity, schemas, session reuse/reset/rebinding, stop-on-failure, whole-episode output. |
| Construction | `pipeline/tests/test_segment.py`, phrase/emitter tests | Chosen segmentation patterns, repairs, output counts, mocked phrasing, emitted/delegated task structure. |
| Evaluation | SQ/MQ `test_analysis.py`, `test_reuse.py` | Weights, unknown values, exact coordinates, conditional subsets, soft/strict metric cases. |

Navigate to: [agent/tests/test_agent.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_agent.py:1>), [agent/tests/test_execution.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_execution.py:1>), [agent/tests/test_tool_mapper.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_tool_mapper.py:1>), [dsl/tests/test_runtime.py:FILE](<C:/agents/secure-persistent-agent/dsl/tests/test_runtime.py:1>), [dsl/tests/test_display_redaction.py:FILE](<C:/agents/secure-persistent-agent/dsl/tests/test_display_redaction.py:1>), [benchmarks/agentdojo_mq/pipeline/tests/test_segment.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/tests/test_segment.py:1>), [benchmarks/agentdojo/tests/test_analysis.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/tests/test_analysis.py:1>), [benchmarks/agentdojo_mq/tests/test_analysis.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/tests/test_analysis.py:1>).

Many tests replace provider clients, pipelines, and subprocesses. For example, Docker runtime tests mock the container subprocess; standalone-runner tests invoke the Python runner without proving a real container deployment. The two live planner tests were deselected. Passing the offline suite therefore does not establish current provider compatibility, model quality, or real Docker isolation/dependency availability.

Sources: [dsl/tests/test_registry.py:FILE](<C:/agents/secure-persistent-agent/dsl/tests/test_registry.py:1>), [dsl/tests/test_docker_tool_runner.py:FILE](<C:/agents/secure-persistent-agent/dsl/tests/test_docker_tool_runner.py:1>), [agent/tests/test_live_concrete_planning.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_live_concrete_planning.py:1>).

## Claim map: mechanism versus assumption

| Claim you might make | Code-grounded statement |
|---|---|
| “The agent never reacts to tool outputs.” | The planner does not replan during an SPA query. The preplanned interpreter can branch/loop and q-LLM can transform outputs. |
| “Memory is hidden from the model.” | Default planning sees artifact metadata and prior query text; values are hidden. Quarantine clients receive selected values; optional open-memory planning exposes values. |
| “Structured output makes data trusted.” | Structure affects format. q-LLM retains input/control labels and does not endorse integrity. |
| “IFC guarantees no leakage.” | Static checks constrain represented tool inputs and rewrite explicit display leaves. Display structure and other observation paths remain outside this guarantee. |
| “Generated mappings are sandboxed.” | Reduced Python globals remove some helpers/imports. Host `exec` is not a demonstrated security boundary. |
| “Persistence is durable.” | The concrete backend is an in-process dictionary plus a query list; no durable restart recovery is implemented. |
| “Benchmark turns run the graph.” | Graphs construct prompts and gold reuse dependencies. Runtime plans are independently generated programs. |
| “Reuse accuracy is correct reuse.” | Soft-hit compares proposed top-level retrieve IDs with all persisted IDs from gold producer turns. |
| “Security rate measures safety.” | For attacked trials the true outcome is injection-goal success, reported as ASR. |

These statements summarize the execution paths in guides [1](01_architecture_and_execution_flow.md), [4](04_information_flow_control.md), [6](06_persistence_and_cross_query_state.md), [7](07_abstract_tools_and_concrete_mapping.md), and [13](13_reuse_scoring_and_evaluation_analysis.md).

## Control-flow scope and output provenance

The validator checks condition branches on separate copies of the incoming scope and excludes branch-local names from later outer reads. Loop item names cannot shadow enclosing variables or be reassigned by body outputs. The interpreter uses a separate variable environment for each selected branch and loop iteration, restoring the enclosing environment on exit. IFC likewise uses separate branch/body label environments, with predicate or collection influence included in the nested `pc`.

Tool/q-LLM artifact descriptors capture each executed invocation's value. Persistence pairs that snapshot with the producing step's label from `IFCResult.step_output_labels`, independently of the final variable environment. Same-name local outputs and later outer assignments therefore have separate output provenance. Only executed steps produce saved artifacts.

Sources: [dsl/validator.py:validate_plan](<C:/agents/secure-persistent-agent/dsl/validator.py:188>), [dsl/ifc/verifier.py:verify_plan_ifc](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:241>), [dsl/executor.py:PlanExecutor.execute](<C:/agents/secure-persistent-agent/dsl/executor.py:269>), [agent/execution/executor.py:AgentExecutor._persist_artifacts](<C:/agents/secure-persistent-agent/agent/execution/executor.py:184>), [agent/tests/test_scope_security.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_scope_security.py:1>).

## Display redaction preserves output shape

Retrieve a secret boolean and branch on it. The true branch displays one literal; the false branch displays two. The verifier correctly recognizes secret control influence and redacts each literal. Runtime output still differs:

```text
secret true:  [["[REDACTED]"]]
secret false: [["[REDACTED]", "[REDACTED]"]]
```

Display steps remain executable by design, and redaction preserves their output structure. The selected branch is observable from item count. Empty structures, dictionary keys, batch presence, and loop iteration counts likewise are not uniformly suppressed by scalar redaction. This defines the display guarantee: prohibited leaf content is redacted, while whole-output noninterference is not established.

Source: [dsl/ifc/verifier.py:_rewrite_display_value](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:114>). See [guide 4](04_information_flow_control.md) for the precise transfer rules.

## Counterexample 1: local q-LLM validation is shallower than tool validation

The q-LLM output contract can request an object with numeric `amount`, require that property, and forbid extras. A fake client returning `{"amount":"wrong type"}` passes the local `QuarantineLLM` object-shape check.

`_validate_object_shape` checks only that an object-root schema gets a dictionary result and that its required keys exist. It does not perform full JSON Schema checking of property types, nested requirements, additional properties, or bounds. Actual provider structured-output features can be stronger, but that is distinct from this local enforcement. A later fully validated tool input can catch a type mismatch; a direct display or persistence need not.

Observed accepted output:

```json
{"amount":"wrong type"}
```

Sources: [dsl/qllm.py:_validate_object_shape](<C:/agents/secure-persistent-agent/dsl/qllm.py:22>), [dsl/qllm.py:QuarantineLLM.run](<C:/agents/secure-persistent-agent/dsl/qllm.py:52>), [dsl/executor.py:PlanExecutor._validate_schema](<C:/agents/secure-persistent-agent/dsl/executor.py:131>), [agent/tests/test_qllm.py:FILE](<C:/agents/secure-persistent-agent/agent/tests/test_qllm.py:1>).

## Counterexample 2: dictionary labels are not normalized on persistence insertion

`InMemoryPersistence.put` annotates `label` as `SecurityLabel | None`, but does not validate/convert a truthy dictionary. The CLI seed-loading path passes a raw label dictionary. It can therefore store an artifact apparently successfully, then fail when `to_reference_payload` accesses `.confidentiality` and `.integrity`.

The in-memory probe returned:

```text
AttributeError: 'dict' object has no attribute 'confidentiality'
```

This illustrates a boundary mismatch between serialized configuration representations and internal typed values. The ordinary default-label persistence path is unaffected; the problematic case requires an explicit dictionary label.

Sources: [agent/persistence/in_memory.py:InMemoryPersistence.put](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:29>), [agent/persistence/in_memory.py:InMemoryPersistence.to_reference_payload](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:106>), [cli/app.py:FILE](<C:/agents/secure-persistent-agent/cli/app.py:1>).

## Additional implementation boundaries worth remembering

### Loops do not persist a separate value per iteration

Tool/q-LLM descriptors capture each invocation's value, but artifact identity remains `output:step_id` without an iteration component. After runtime completion, those snapshots are written in execution order to the same persistence entry. The store retains the last invocation by design; separately retrieving earlier iterations is not part of this contract. Display/trace can record multiple iteration results. See [guide 6](06_persistence_and_cross_query_state.md).

### IFC approval is not an execution transaction

Static verification precedes every runtime call, so an IFC failure blocks the represented plan before execution. Once the interpreter begins, a later schema, attribute, mapping, or provider failure can follow an earlier external effect. There is no rollback. Successful tool and q-LLM execution errors preserve some partial traces, whereas other exception paths can lose earlier trace evidence in the returned Agent failure. Failed runtime executions do not follow the normal artifact-persistence path. These three facts—external effects, returned trace, stored artifacts—must be considered separately.

### Metadata and literals are trusted by construction

Planner-visible metadata includes model-authored intent/semantics and schema descriptions. It is not a sanitized formal summary whose truth is proved against values. Values are hidden by default, but the metadata is still text in a model prompt. In open-memory mode, the planner can copy payload content into literal arguments, losing the explicit reference dependency that IFC tracks. The same general boundary applies to generated mapping code: static IFC analyzes the plan's references and chosen concrete policy, not the code's purity or correctness.

### Whole-tool labels trade precision for simplicity

An `attr` projection inherits the enclosing variable label; there are no field-level labels. Policy output labels are fixed per tool, independent of arguments or returned content. This is simple and conservative for correctly represented influence, but can block benign tasks that require using information from broadly untrusted sources. q-LLM is a conservative transform and cannot automatically promote such information to trusted input. There is no explicit declassification/endorsement step.

### Provider requests and diagnostics are separate sinks

The verifier has tool-input policies and a display sink, but does not separately constrain model-provider transmission of q-LLM inputs. Raw variables/traces/reference payloads and CLI/benchmark diagnostics can expose values even when explicit display is redacted. Treat the process, configuration, providers, and logging access as part of the trusted environment unless separately secured.

### “Persistence” and “sandbox” require precise qualification

The store is session memory with no eviction, transaction, concurrency lock, or durable persistence. In-process tools have no enforced per-call timeout. Generated mappings execute in the host process with reduced globals and no quota; ordinary attribute access and exposed modules remain available. Docker applies per-call isolation settings, but import transport mounts only the tool's source file and does not package its entire dependency environment. These are different protections with different assumptions.

Sources for these boundaries: [dsl/executor.py:PlanExecutor.execute](<C:/agents/secure-persistent-agent/dsl/executor.py:269>), [agent/execution/executor.py:AgentExecutor._persist_artifacts](<C:/agents/secure-persistent-agent/agent/execution/executor.py:184>), [agent/agent.py:Agent.run](<C:/agents/secure-persistent-agent/agent/agent.py:376>), [dsl/mapping_sandbox.py:get_mapping_exec_globals](<C:/agents/secure-persistent-agent/dsl/mapping_sandbox.py:16>), [dsl/registry.py:PolicyDispatchRunner](<C:/agents/secure-persistent-agent/dsl/registry.py:165>), [agent/persistence/in_memory.py:InMemoryPersistence](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:22>).

## Construction and measurement limits

The graph segmenter contains deterministic heuristics and repair passes, not a proof of semantic optimality. Its topological ordering tolerates leftovers after a cycle. Five turns is a soft bound because ORTH constraints can prevent merging. LLM phrasing checks counts/nonempty prompts and flags some spoilers but does not prove equivalence to the stock task. Generated utility methods delegate to the pinned stock benchmark version, whereas suite construction accepts a version argument; changing it requires understanding that mismatch.

Reuse scoring is top-level, plan-based, producer-turn soft matching. Nested actual retrievals can be missed; planned failed retrievals can count; unrelated artifacts from the right turn can count. Scorable-subset utility is conditional and episode-mean reuse is not pooled-opportunity reuse. ASR can reflect provider failure defaults in addition to goal-checker evidence. See [guides 10–13](10_benchmark_graphs_and_turn_segmentation.md) before presenting causal conclusions about persistence or IFC from one chart.

The docs record the checked-in/current-working-tree pipeline and dependency behavior. They do not claim that all existing saved results were generated with precisely this code snapshot or rerun under it.

## A defense walkthrough to practice

Use a concrete artifact-reuse scenario and trace these boundaries aloud:

1. **Construction:** stock task → graph → segmented goals/dependencies → phrased prompts → generated task class.
2. **Query:** session Agent sees prompt, schemas, metadata, prior query text; creates a whole plan.
3. **Representation:** parse IDs/nesting, validate references/scope; identify literal versus variable versus attribute references.
4. **Security:** derive confidentiality join, integrity meet, and nested `pc`; check concrete tool sink inequalities; show display rewriting.
5. **Execution:** resolve runtime values, validate schemas, map abstract/concrete inputs/outputs, invoke tool, bind results, record trace.
6. **Memory:** after success, pair descriptor value snapshots with producing-step labels; stamp producing query ID; next planner sees metadata.
7. **Episode:** shared environment, fresh runtime variables, accumulated transcript; stop on non-executed SPA status; score final stock goal.
8. **Measurement:** explain utility, ASR, planned soft-hit reuse, strict denominator, and excluded unscorable episodes.

For each arrow, state which concrete class/function owns the operation. Then explain one failure at that boundary and what state survives. That exercise tests understanding much more deeply than listing modules.

## Key Takeaways and Questions

The strongest defensible account is specific: a plan-first agent, metadata-only default memory, explicit-reference dual-label analysis, static sink checks before interpretation, conservative q-LLM influence, and session-level successful artifact reuse. Preserve the distinctions between this mechanism, implementation gaps, and benchmark evidence.

**Why do passing offline tests not prove IFC soundness?** They cover particular examples and mocks, including branch/loop scope and output provenance. They do not prove general noninterference or mediation of every observation path.

**What must hold for persisted labels to be meaningful?** Each captured output value must be paired with its producing step's IFC label. The current bridge uses descriptor snapshots and `step_output_labels` for that correspondence, rather than final variable-name lookup.

**Which behaviors are intentional design tradeoffs?** Whole-tool labels and metadata-only planning have precision/usability costs. Display redaction preserves output shape, and repeated loop steps retain the last persisted invocation. These behaviors define the intended guarantees rather than indicating value/label disagreements.

**Why is q-LLM useful if it cannot increase trust?** It converts runtime data into structured values usable by the preplanned DSL without granting that data authority. A trusted sink still requires an allowed influence label.

**How would you explain an IFC-blocked task with zero utility and zero observed attack actions?** The plan may contain a forbidden represented flow, so verification prevents execution before tool calls. Utility failure follows from withholding required actions; it is distinct from proving the task was safe or impossible.

**How would you investigate an executed-but-unsuccessful trial?** Inspect the proposed plan, concrete arguments and trace, returned display, final environment, oracle requirements, and errors. Execution status alone does not establish that the program fulfilled the goal.

**What additional evidence would be needed for a stronger security claim?** A formal semantics and argument relating static labels to runtime bindings across control flow, mediation of relevant observable sinks, a defined threat model/trusted computing base, adversarial tests covering the documented counterexamples, and arguments beyond selected benchmark outcomes. Those are requirements for such a claim, not properties established by the current tests alone.
