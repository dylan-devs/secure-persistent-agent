# Agent orchestration and planning

Related: [architecture](01_architecture_and_execution_flow.md), [mapping](07_abstract_tools_and_concrete_mapping.md), [persistence](06_persistence_and_cross_query_state.md).

## Responsibilities and construction

`Agent` coordinates model-based planning, optional abstract tool synthesis/mapping, runtime execution, query provenance, and result/error reporting. It is not the DSL interpreter and does not independently recompute IFC labels.

Its externally supplied dependencies are a text-generating model, a `ToolSet`, a dictionary of tool implementations, optional import paths, a persistence store, optional q-LLM/embedding clients, and an IFC configuration path. It also carries planning mode, candidate filtering settings, the value-visibility ablation, and a progress callback.

Sources: [agent/agent.py:Agent](<C:/agents/secure-persistent-agent/agent/agent.py:78>), [agent/agent.py:Agent.__post_init__](<C:/agents/secure-persistent-agent/agent/agent.py:107>), [agent/agent.py:Agent._validate_mode](<C:/agents/secure-persistent-agent/agent/agent.py:144>), [agent/agent.py:Agent._validate_tool_coverage](<C:/agents/secure-persistent-agent/agent/agent.py:150>).

Construction performs these checks and wiring operations:

1. Mode must equal `concrete` or `abstract`; abstract mode requires an embedding model. Unlike the lower runtime config loader, this check does not normalize case/whitespace.
2. Every advertised concrete tool name must have an entry in the implementation dictionary. Extra implementations are allowed. This check tests names; callable validity is established by loaders or invocation, not this set comparison.
3. IFC configuration is loaded and split into lattice, tool policies, execution policies, query label, and display label.
4. `DSLPlanner`, `AbstractToolGenerator`, and `ToolMapper` all receive the same general text model. The mapper gets the embedding model and filtering settings.
5. `AgentExecutor` receives the tool/persistence objects and effective security/backend configuration. Its defaults complete omitted settings.

The executor deep-copies policy/lattice/mapping configuration, but keeps the tool and persistence object references. MQ tool rebinding relies on that shared dictionary identity.

## Planning contracts and model-visible inputs

The concrete planner receives five conceptual inputs: current user query, tool catalog, artifact summaries, completed prior queries, and optional operational context. The query is placed in the user message. The DSL specification, catalog, metadata/history, reference examples, and context form the developer-side prompt.

`planner_prompt` selects either a metadata-only specification or an open-memory specification. Both share the DSL vocabulary and reference/scoping rules. The open-memory variant explicitly allows listed stored values to be copied into literals. Prompts prefer deterministic tools when possible, prescribe object-shaped q-LLM schemas, and describe reuse of matching prior data without repeating prior side effects.

These instructions help generation, but they are not identical to the validator. For example, the prompt requires strict object schemas for q-LLM provider compatibility; the DSL validator only checks that `output_schema` is a dictionary. See [guide 3](03_dsl_representations_and_validation.md) and [guide 8](08_models_quarantine_configuration_and_cli.md).

Sources: [agent/planner/generator.py:DSLPlanner._build_prompts](<C:/agents/secure-persistent-agent/agent/planner/generator.py:22>), [agent/planner/generator.py:DSLPlanner.generate](<C:/agents/secure-persistent-agent/agent/planner/generator.py:48>), [agent/planner/prompts.py:planner_prompt](<C:/agents/secure-persistent-agent/agent/planner/prompts.py:726>).

## Concrete planning walkthrough

`_plan_concrete` calls `DSLPlanner.generate` with the concrete catalog and current metadata/history view. On return it updates `_latest_plan`, emits the `concrete_plan` progress event, and returns the typed plan.

`generate` strips/checks the query, constructs prompts, calls `model.generate(developer_prompt, developer_prompt=..., user_prompt=..., **llm_kwargs)`, parses the response, and hands the dictionary to `parse_plan`. Invalid JSON/object results become `InvalidModelResponseError(stage="planner")`, including only the first 200 raw response characters in the message. Errors from `parse_plan` are DSL validation errors rather than that agent error.

`parse_json_response` deliberately uses `JSONDecoder.raw_decode`: it accepts the first JSON object even if another JSON object or prose follows it. It can strip a leading Markdown fence. This tolerance is tested; do not claim that every accepted model response contains exactly one JSON object and nothing else.

Sources: [agent/agent.py:Agent._plan_concrete](<C:/agents/secure-persistent-agent/agent/agent.py:296>), [agent/utils.py:parse_json_response](<C:/agents/secure-persistent-agent/agent/utils.py:7>), [agent/tests/test_utils.py:test_uses_first_json_object_when_model_emits_two_concatenated](<C:/agents/secure-persistent-agent/agent/tests/test_utils.py:40>).

## Abstract planning walkthrough

```text
abstract_tools = synthesize_tools(current_query, abstract_context)
plan = plan_against(abstract_tools, artifact_summaries, prior_queries, planner_context)
referenced = recursively_collect_tool_names(plan)
tool_mappings = map_only(referenced, abstract_tools, concrete_tools, mapper_context)
return plan
```

`AbstractToolGenerator` sees the current query and abstract context, not the concrete tool catalog supplied to the mapper. It converts generated JSON to `ToolSet`. The planner then receives that abstract catalog. The mapper receives the abstract schemas, concrete schemas, and the **set of names used by the plan**.

Unused abstract tools do not generate embedding/mapping work. A plan with only retrieval/display can therefore have an empty selected mapping set. Conversely, a tool mentioned inside a branch that will be false still requires mapping because the name collector visits both branches; mapping does not evaluate predicates.

`_latest_plan` is saved before mapping starts. If mapping fails, the resulting failure record can preserve the generated plan that caused the failed mapping. The public `abstract_tools` and `tool_mappings` fields expose generated state for inspection. They are not reset together at the beginning of every `run`; a failure early in a later abstract query can therefore leave earlier mapping state in those inspection fields. Treat them as mutable agent diagnostics, not unconditional proof of a particular turn's successful mapping.

Sources: [agent/agent.py:Agent._plan_abstract](<C:/agents/secure-persistent-agent/agent/agent.py:316>), [dsl/tools.py:collect_tool_step_names](<C:/agents/secure-persistent-agent/dsl/tools.py:24>), [agent/abstract_tools/generator.py:AbstractToolGenerator.generate](<C:/agents/secure-persistent-agent/agent/abstract_tools/generator.py:33>).

## Query lifecycle and failure boundaries

`run` establishes provenance before planning. `begin_query` allocates a pending ID and rejects blank/reentrant queries. `artifact_ids` begins empty. The initial `artifact_store` event includes planner-visible artifacts and prior queries. `_latest_plan` is cleared, then planning/execution occur inside the main `try`.

If successful, execution returns displays/variables/trace, and `artifact_ids` is filled from the execution bridge's newly persisted IDs. The success event reports trace length and display-batch count, not every individual interpreter step.

If unsuccessful, the method normally returns a typed failure result. `raise_on_dsl_error=True` also reraises agent and unexpected exceptions despite its narrower name. `finally` calls `finish_query`, so failed queries within the main block appear in completed history with an empty produced-artifact list.

There are exceptions to that cleanup statement: `begin_query` and the initial progress callback run **before** the `try`. A callback exception at the initial event can leave a pending query. A callback error inside exception handling or completion can also escape normal reporting. Progress callbacks are ordinary synchronous calls, without protective isolation.

Source: [agent/agent.py:Agent.run](<C:/agents/secure-persistent-agent/agent/agent.py:376>), [agent/agent.py:Agent._emit](<C:/agents/secure-persistent-agent/agent/agent.py:283>).

## Result taxonomy

`AgentResult.succeeded` means `status == "executed"`. It does not mean the user goal was solved; benchmark utility determines that separately. Success contains the original planned DSL, final variables, display batches, execution trace, planning mode, and generated tool/mapping inspection objects.

| Exception family | Returned status | Typical trigger |
|---|---|---|
| `IFCVerificationError` | `ifc_failed` | Tool sink refuses represented influence or reference label is missing. |
| `DSLValidationError` | `validation_failed` | Undefined reference, malformed DSL, output assignment rule. |
| `DSLConfigError` | `config_failed` | Invalid lattice/policy/registry settings. |
| `SchemaValidationError` | `schema_failed` | Abstract/concrete tool input/output contract violation. |
| `ToolMappingError` or `AgentToolMappingError` | `tool_mapping_failed` | Mapping selection or execution fails. |
| `ToolExecutionError` | `tool_failed` | Concrete registry call raises. |
| `QLLMExecutionError` | `qllm_failed` | Structured helper call or local shape check fails. |
| Other `DSLExecutionError` | `execution_failed` | Bad attribute path, non-list loop collection, etc. |
| Other `DSLRuntimeError` | `dsl_failed` | Runtime failure outside more specific subclasses. |
| Other `AgentError` / unexpected exception | `agent_failed` | Invalid model response / internal or provider exception. |

Source: [agent/agent.py:Agent._build_failure_result](<C:/agents/secure-persistent-agent/agent/agent.py:482>), [dsl/errors.py:ToolExecutionError](<C:/agents/secure-persistent-agent/dsl/errors.py:101>), [agent/errors.py:AgentToolMappingError](<C:/agents/secure-persistent-agent/agent/errors.py:24>).

Failure results have empty displays and variables. IFC failures expose serialized violations. Tool and q-LLM exceptions can preserve a partial trace snapshot; schema/mapping/general execution failures do not get that same trace recovery in the result builder. Unexpected exceptions include a traceback and stage; DSL result building does not automatically serialize all rich schema/mapping exception fields into `error_details`.

`last_runtime_result` points to the executor's last successful runtime return. It is assigned after `runtime.run` returns and is not cleared before every call. A failed current query can leave this property holding the previous query's runtime result. It must not be presented as current failure-state evidence.

## Example: a failed follow-up still contributes context

Suppose query `q1` successfully reads an artifact, `q2` proposes a forbidden send, and `q3` asks for a summary. The history visible while planning `q3` contains all three? No: it contains completed `q1` and `q2`; `q3` is pending and excluded. `q1` lists its produced artifact IDs; `q2` lists none. The artifact from `q1` remains available. The failed payment has not created an artifact merely because it appeared in `q2`'s plan.

The current query record stores the stripped text, but there is no stored success/failure status in `QueryRecord`. The planner sees that `q2` was requested, not a detailed structured failure result. This is useful session context with limited outcome information.

## Design choices and operational limitations

There is one planning attempt per `Agent.run`; the code has no repair/replan loop after runtime failure. That reduces feedback of hostile outputs into action selection, but means a schema mistake or missing projected key stops the query. Benchmark runner retry rules concern missing assistant output, not an agent-internal plan repair mechanism.

Mode/policy/model selection remains configuration-driven. The agent itself does not infer a security policy from natural language, distinguish safe/unsafe recipients, or authorize a tool based on semantic task intent. It trusts labels and the structure of represented dependencies.

The mutable agent/persistence fields and single pending-query slot support sequential sessions. There are no locks or concurrency-safe orchestration guarantees. The name “persistent” refers to reuse across queries within an object/session, not an automatic durable database.

## Key Takeaways and Questions

Remember that the agent delegates language semantics and IFC to lower layers. Its important algorithms are ordering, dependency preparation, lifecycle management, and translating exceptions into inspection results.

**Why synthesize a whole palette but map only part of it?** The plan determines the used names; unused schemas need no binding. `_plan_abstract` collects names recursively after planning and passes that set to `ToolMapper.generate`.

**Does a successful `AgentResult` prove task utility?** No. It proves normal runtime completion. A well-typed plan can compute the wrong answer or perform the wrong permitted action.

**Why save `_latest_plan` before mapping?** A mapper exception happens before `plan` is returned to `run`; the saved plan allows the failure result to preserve what was generated.

**What happens to history when the verifier blocks a query?** The main `finally` completes its query record with no produced IDs. Earlier artifacts remain.

**Can `last_runtime_result` describe an earlier turn?** Yes. It updates only on a runtime return, so failure does not invalidate the prior successful result.
