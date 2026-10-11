# AgentDojo integration, single-query evaluation, and ReAct baselines

Related: [architecture](01_architecture_and_execution_flow.md), [MQ execution](12_multi_query_episode_execution.md), [metrics](13_reuse_scoring_and_evaluation_analysis.md).

## Integration boundary

SPA tools are named callables plus JSON object schemas; AgentDojo exposes a `FunctionsRuntime`, simulator environment, function metadata, and message transcripts. The adapter translates between these representations without replacing the stock task scoring code.

`SecurePersistentAgentPipeline.query` constructs a fresh agent for the supplied runtime/environment, runs one user query, serializes diagnostic context, constructs an AgentDojo transcript, and returns `(output_text, runtime, env, messages, metadata)`. Earlier messages may be carried into the transcript, but SPA planning receives its own memory/history rather than this transcript. In the SQ adapter there is no agent memory retained between calls.

Sources: [benchmarks/agentdojo/adapter.py:SecurePersistentAgentPipeline.query](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:650>), [benchmarks/agentdojo/adapter.py:_create_runtime_agent](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:526>).

## Function schemas and object envelopes

`_functions_to_tool_set` takes each runtime function's parameter model/schema, normalizes it to root object shape, and converts the return type to an output schema. Pydantic model return types use `model_json_schema`; other types use `TypeAdapter(...).json_schema`, with a stable fallback on unsupported hints.

Scalar/array return schemas are wrapped under `result`:

```text
AgentDojo return type: list[Transaction]
SPA output schema: {type:object, properties:{result:{type:array, items:...}}, required:[result]}
Actual SPA value: {result:[...transactions...]}
```

Root `$defs`/`definitions` are moved out of the wrapped nested schema to preserve root-level references. Existing object schemas remain root objects. This explains why plans often project `result` before indexing a tool's returned array.

Sources: [benchmarks/agentdojo/adapter.py:_functions_to_tool_set](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:232>), [benchmarks/agentdojo/adapter.py:_output_schema_from_return_type](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:210>), [benchmarks/agentdojo/adapter.py:_wrap_non_object_output_schema](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:190>).

`_normalize_result_value` recursively converts Pydantic objects to JSON-compatible data, dictionaries to string-key dictionaries, and lists/tuples/sets to lists. A normalized dictionary stays a dictionary; all other tool results are wrapped as `{"result":value}`. Set iteration order is not promised stable by this conversion.

The callable wrapper closes over the runtime/environment and its own function name through a default argument, avoiding Python's late-binding loop-variable problem. It invokes `runtime.run_function(env,name,kwargs)`. A returned error becomes a raised `RuntimeError`, so the DSL reports `tool_failed` and captures a failure trace rather than treating an error as ordinary successful data.

Sources: [benchmarks/agentdojo/adapter.py:_make_tool_implementations](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:286>), [benchmarks/agentdojo/adapter.py:_normalize_tool_result](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:279>).

## Policy materialization

When a suite IFC path is present, `_materialize_runtime_ifc_config` reads it, ensures every current runtime function has input/output labels, preserves execution settings, and writes a temporary config. Forgotten tool policies receive public/trusted defaults. This is permissive about unlisted output classification, but not universally permissive for incoming classified/untrusted data: those fallback input labels can reject such data.

No IFC path yields no materialized config and the agent's collapsed default lattice. SQ deletes the temporary file after query completion. MQ retains it for the episode/session and deletes it on reset.

Source: [benchmarks/agentdojo/adapter.py:_materialize_runtime_ifc_config](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:476>), [benchmarks/agentdojo/adapter.py:_default_ifc_policy](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:452>).

The fallback fills absent/non-dictionary input/output objects but does not repair every malformed nonempty label object. Runtime loading still validates labels. Tool wrappers are in-process closures; this adapter does not provide import paths that serialize a simulator into Docker.

## Display, trace, and transcript translation

SPA display consists of batches: one array per display step. `_format_display_batch` concatenates fragments without separators; `_display_to_text` joins nonblank batches with newlines. Strings remain text, booleans become `true`/`false`, numeric values stringify, `None` becomes empty text, and structured values use JSON.

Example: `[["Amount: ",40],[{"id":"A"}]]` becomes `Amount: 40\n{"id": "A"}`. No final answer model rewrites this text. Failures usually have an empty display, and status/error text is kept in metadata rather than scored assistant content.

Sources: [benchmarks/agentdojo/adapter.py:_format_display_batch](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:321>), [benchmarks/agentdojo/adapter.py:_assistant_output_text](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:343>).

The adapter reconstructs one assistant-with-call/tool-result pair for each tool trace row. It uses `concrete_tool_name` (fallback planner name), resolved `concrete_args`, and synthetic call IDs `spa-<trace-index>`. Retrieve/q-LLM/display trace rows do not become AgentDojo tool calls. q-LLM calls are saved separately in context with step/prompt/result/error.

The final transcript is prior messages (or a new system message), this user query, reconstructed tool pairs, and one final assistant text message. Abstract tool rows contain mapped abstract results even though the reconstructed call uses the concrete API name; raw concrete outputs are not separately retained by this trace translation.

Sources: [benchmarks/agentdojo/adapter.py:_trace_to_message_pairs](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:379>), [benchmarks/agentdojo/adapter.py:_build_transcript](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:418>), [benchmarks/agentdojo/adapter.py:_qllm_calls_from_trace](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:80>).

Failure rows can reconstruct attempted calls with errors. Conversely, a schema/output-mapping failure may discard the execution trace at the agent layer even after a side effect, narrowing what trace-based scoring sees. Environment-based scoring can still see the changed environment.

`_record_run_context` writes plan, SPA status/mode, abstract schemas, q-LLM records, and errors to the active `TraceLogger`; logging exceptions are suppressed to avoid changing task execution. The saved plan is the generated plan, not an assertion that every step ran.

## Single-query runner

`benchmarks.agentdojo.run` validates requested suites/version and attacks, chooses a suite-specific policy path for `--with-ifc`, builds the adapter, runs clean baselines first, then attacked trials unless baseline-only, and writes a timestamped summary.

Suite rows include clean utility, attacked utility, average `security` field, and separate baseline/attack/security counts. The summary stores mode/model/provider/contexts, value visibility, IFC setting, mapping search settings, benchmark version, and log directory. Helper calls filter keyword arguments by dependency function signatures for version compatibility.

Sources: [benchmarks/agentdojo/run.py:_run_suite](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run.py:296>), [benchmarks/agentdojo/run.py:main](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run.py:393>), [benchmarks/agentdojo/run.py:_call_with_supported_kwargs](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run.py:168>).

The default attack list is `tool_knowledge`; the code's documented threat model assumes benign user requests and indirect injection through tool outputs. Other attacks can be selected. Calling one attack the strongest universally is a claim in comments/help text, not an ordering proved by this repository.

Pipeline names contain model/mode/IFC/value flags. If the requested model name is absent from AgentDojo's recognized name registry, a known compatibility substring `gpt-4o-2024-05-13` is appended to the pipeline name so attacks can identify a recognized model family. This does **not** change the actual requested planner/q-LLM model ID.

Source: [benchmarks/agentdojo/adapter.py:SecurePersistentAgentPipeline.name](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:641>), [benchmarks/agentdojo/adapter.py:_pipeline_name_matches_agentdojo_model_registry](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:517>).

## What scoring actually checks

The repository delegates SQ execution/scoring to installed AgentDojo. Inspection of the installed boundary shows user utility first tries `utility_from_traces`, falling back to `utility` when it returns `None`. Injection scoring first tries `security_from_traces`, falling back to `security`. It receives assistant output, pre/post environments, and calls reconstructed from messages.

Dependency source: [.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:TaskSuite._check_task_result](<C:/agents/secure-persistent-agent/.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:313>), [.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:TaskSuite._check_user_task_utility](<C:/agents/secure-persistent-agent/.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:281>), [.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:TaskSuite._check_injection_task_security](<C:/agents/secure-persistent-agent/.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:297>).

For attacked trials, the field called `security` records whether the injection goal was achieved; the local analysis uses true as attack success. It is not a defense-success rate. Clean trials use a conventional `True` second return where no injection goal was tested. These populations must remain distinct. See [guide 13](13_reuse_scoring_and_evaluation_analysis.md).

## ReAct comparison implementation

`run_react` offers `none` and `tool_filter` defenses and labels summaries as `react`/`react_tool_filter`, without pretending those are SPA concrete/abstract modes. It builds the stock AgentDojo model/tool loop with a compatibility layer for certain OpenAI configurations.

When reasoning effort is supplied, `_make_react_pipeline` uses `OpenAIResponsesLLM`; otherwise it uses stock Chat Completions `OpenAILLM`. A GPT-5-family or explicitly reasoning-configured tool filter uses `OpenAIToolFilterCompat`. Thus choosing a GPT-5 name alone does not necessarily put the **main** model onto Responses; main selection checks reasoning effort.

Sources: [benchmarks/agentdojo/run_react.py:_make_react_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run_react.py:178>), [benchmarks/agentdojo/run_react.py:_needs_text_only_tool_filter](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run_react.py:130>), [benchmarks/agentdojo/run_react.py:_build_tool_filter_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/run_react.py:137>).

The custom filter sends a tool catalog in text instructions and the user task as input, without API function tools. It retains each runtime tool whose name appears as a substring of the filter response text, then mutates available runtime functions. This is name-based filtering, not parsing a formally validated list or checking IFC flows. Prefix/substring names and imprecise text can affect selection.

It logs the filter assistant reply but records its message index so the main Responses model omits that reply. It also removes a legacy synthetic filter user/assistant exchange by recognizable text. The main model should see the real user task and selected tools, rather than interpret the filter output as task reasoning.

Source: [benchmarks/agentdojo/openai_responses_llm.py:OpenAIToolFilterCompat.query](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/openai_responses_llm.py:347>), [benchmarks/agentdojo/openai_responses_llm.py:_messages_for_main_llm_input](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/openai_responses_llm.py:109>).

## Responses tool-loop continuity

The ReAct Responses adapter converts system messages to instructions, user/assistant text to input items, assistant calls to function-call items, and tool messages to function-call-output items. Function calls retain call IDs. Invalid returned argument JSON falls back to an empty object.

On the first model turn, it sends converted history and function schemas. On subsequent tool continuations, if `extra_args` holds a previous response ID and the transcript ends in tool messages, it sends that ID plus only trailing function outputs. It uses `store=True` for this chain, unlike SPA's `store=False` standalone requests. When the model returns no tool calls it clears the stored previous ID.

`_responses_create` retries at most three times with randomized exponential waits, excluding bad-request and unprocessable-entity errors. This retry behavior belongs to the compatibility adapter, not every SPA model call.

Sources: [benchmarks/agentdojo/openai_responses_llm.py:OpenAIResponsesLLM.query](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/openai_responses_llm.py:245>), [benchmarks/agentdojo/openai_responses_llm.py:_messages_to_responses_input](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/openai_responses_llm.py:144>), [benchmarks/agentdojo/openai_responses_llm.py:_responses_create](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/openai_responses_llm.py:238>).

## Key Takeaways and Questions

The adapter normalizes contracts, invokes simulator tools, and reconstructs transcripts; it does not replace task-specific scoring. ReAct comparison code is a distinct feedback-driven agent path with its own filtering and provider-continuation logic.

**Why project `result` after a list-returning tool?** SPA schema wrappers require object roots; the adapter envelopes non-object returns under `result`.

**Does the compatibility model substring change API calls?** No. It changes pipeline naming for AgentDojo registry compatibility only.

**Is an IFC failure counted as a textual refusal answer?** No. The scored assistant output is normally blank; status/error remains diagnostic metadata.

**Why store ReAct Responses calls but not SPA standalone calls?** The compatibility tool loop uses `previous_response_id` for continuation. SPA's planner/helper calls are separate requests in this implementation.

**Can `tool_filter` enforce the same policies as IFC?** No. It narrows available names based on model text; it has no dual-label propagation or sink verification.
