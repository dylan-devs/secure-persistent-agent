# Model adapters, quarantine, configuration, and CLI

Related: [planning](02_agent_orchestration_and_planning.md), [tool execution](05_execution_engine_and_tool_backends.md), [persistence](06_persistence_and_cross_query_state.md).

## Model interfaces and actual implementations

Three protocols separate capabilities: `SupportsGenerate.generate` returns text, `SupportsStructuredGenerate.generate_structured` returns a structured value, and `SupportsEmbed.embed` returns vectors. `Agent` can therefore use fake deterministic models in tests while the production adapters make provider requests.

`create_generator` chooses OpenAI for provider `openai` or a model name starting `gpt`, Anthropic for provider `anthropic` or name starting `claude`, otherwise `LocalLLM`. Name-prefix selection can override a conflicting provider: a `gpt...` name takes the first OpenAI branch. `LocalLLM` is an echo-like stub returning `[name] prompt`, not a local inference engine that solves DSL planning.

Structured and embedding factories support only OpenAI in this code; unsupported explicit providers raise. A Claude planning model does not imply a Claude structured helper is available. The CLI constructs a structured generator unconditionally, so a non-OpenAI planning provider generally needs a separately supported q-LLM provider configuration.

Sources: [agent/generators/models.py:SupportsGenerate](<C:/agents/secure-persistent-agent/agent/generators/models.py:84>), [agent/generators/models.py:create_generator](<C:/agents/secure-persistent-agent/agent/generators/models.py:321>), [agent/generators/models.py:create_structured_generator](<C:/agents/secure-persistent-agent/agent/generators/models.py:332>), [agent/generators/models.py:create_embedding_generator](<C:/agents/secure-persistent-agent/agent/generators/models.py:343>).

## Text generation request construction

The OpenAI text adapter uses the **Responses API**, despite its class/docstring references to chat models. `_openai_responses_instructions_and_input` consumes developer/user kwargs and produces `instructions` plus the user task as `input`. Without role-separated kwargs, it sends the stripped prompt as the input. Missing paired user/developer content is rejected.

`OpenAILLM.generate` creates a client per call, selects explicit API key or environment key, sets model/input/`store=False`, and adds instructions if present. It maps `max_completion_tokens`, then `max_tokens`, to `max_output_tokens`. It returns `response.output_text` or an empty/string fallback.

For names starting `gpt-5`, the adapter omits temperature and optionally sets `reasoning.effort`; for other names it may send temperature and does not add reasoning through this branch. These are string-based adapter decisions, not a dynamic model capability registry. Describing them does not require assuming current provider capabilities beyond the code.

Sources: [agent/generators/models.py:_openai_responses_instructions_and_input](<C:/agents/secure-persistent-agent/agent/generators/models.py:38>), [agent/generators/models.py:OpenAILLM.generate](<C:/agents/secure-persistent-agent/agent/generators/models.py:131>).

The Anthropic adapter puts developer/system instructions into the system field and the query into a user message, calls `messages.create`, defaults max tokens to 512, and concatenates text blocks. The general adapters have no repository-level retry decorator. The ReAct Responses compatibility adapter has its own retry policy; it is a different code path.

Source: [agent/generators/models.py:AnthropicLLM.generate](<C:/agents/secure-persistent-agent/agent/generators/models.py:181>).

## Quarantined helper: request boundary

The interpreter resolves q-LLM `inputs`, wrapping a non-list value as a one-element list. It strips/coerces the prompt and passes the schema to `QuarantineLLM.run`. The structured client receives only this step's prompt, inputs, schema, and config; the agent does not send it the complete DSL plan, artifact store, tool catalog, or prior conversation as additional fields.

`OpenAIStructuredLLM` sends a JSON input object `{"prompt":...,"inputs":[...]}`, fixed helper instructions, model, `text.format={type:"json_schema",name:"qllm_output",schema:...}`, and `store=False`. It supplies no `tools` field. It JSON-decodes the returned output text and rejects non-JSON text/non-string content. The configured client name determines the requested model; `QLLMConfig.provider/model` are not used to instantiate a new client inside this adapter.

Sources: [agent/generators/models.py:OpenAIStructuredLLM.generate_structured](<C:/agents/secure-persistent-agent/agent/generators/models.py:217>), [dsl/qllm.py:QuarantineLLM.run](<C:/agents/secure-persistent-agent/dsl/qllm.py:52>).

Quarantine means separation of *capabilities and planning feedback*, not that the model cannot be influenced by hostile input or cannot return wrong data. Its output inherits the input/`pc` label. A constrained JSON string can still contain attacker-chosen text or an incorrect recipient. The IFC rule prevents those influences from reaching sinks with higher integrity requirements when represented explicitly.

The q-LLM request itself is not checked against a provider-specific confidentiality sink policy. Classified data can be supplied to the configured structured model. If deployment requires such a transport restriction, it is not presently established by `verify_plan_ifc`.

## Local schema check versus provider constraints

The module-level `_validate_object_shape` helper called by `QuarantineLLM.run` checks only:

- if root type is `object`, returned value must be a dictionary;
- listed required keys must be present.

It does not locally enforce property types, nested schemas, `additionalProperties`, array items, enums, or numeric bounds. For a non-object root schema it returns without checks. Provider formatting constraints are a separate mechanism; local tests using fake clients can return `{"amount":"wrong type"}` for a numeric field without this shape check rejecting it.

The planner prompt prescribes root object schemas, `additionalProperties:false`, all properties required, and array items. The DSL validator checks only that `output_schema` is a dictionary. `OpenAIStructuredLLM` sends the schema as-is, without rewriting it or adding a `strict` flag here. Unsupported provider schemas can fail at the external request; such failure is reported as q-LLM failure.

Source: [dsl/qllm.py:_validate_object_shape](<C:/agents/secure-persistent-agent/dsl/qllm.py:22>), [agent/planner/prompts.py:planner_prompt](<C:/agents/secure-persistent-agent/agent/planner/prompts.py:726>), [agent/tests/test_qllm.py:test_openai_structured_llm_uses_schema_and_maps_gpt5_max_tokens](<C:/agents/secure-persistent-agent/agent/tests/test_qllm.py:19>).

This contrasts with the full `jsonschema` checks for tool inputs/outputs. A downstream tool's schema may later reject a malformed q-LLM field, but a display-only q-LLM result has no automatic full local schema validation beyond object shape.

## Embedding adapter

`OpenAIEmbeddingModel.embed` returns `[]` for empty input, coerces texts to strings, rejects blank texts, creates a client, calls `embeddings.create(model=...,input=...)`, and returns each response item's vector in response order. The mapper checks vector count/dimension and normalization; the adapter does not independently validate all numeric values or map results by returned indices.

Source: [agent/generators/models.py:OpenAIEmbeddingModel.embed](<C:/agents/secure-persistent-agent/agent/generators/models.py:299>).

## Configuration path and defaults

Agent IFC loading and DSL runtime config loading have different responsibilities.

`load_ifc_config` uses a resolved path or returns `{}`. A nonexistent **relative** path resolves to `None` and therefore permissive defaults. An absolute requested path is returned even if nonexistent, so reading it raises. This distinction is useful when explaining missing-config behavior.

`AgentExecutor` defaults to single-label lattices (`public` and `trusted`), matching tool input/output labels and query `pc`. A display label omitted at the agent layer follows the query label. Explicit display policy remains independent. These defaults implement the benchmark's `--no-ifc` ablation through collapsed labels while still running the verifier.

The lower `load_runtime_config` requires nonempty tool registry/policies, lattice objects, q-LLM provider/model, and explicit display policy. It validates policy/reference/display labels against known lattice labels, checks schema-registry values are dictionaries, validates planning mode, and parses per-tool execution blocks. It rejects obsolete global `tool_execution` config.

Sources: [agent/loading.py:resolve_ifc_config_path](<C:/agents/secure-persistent-agent/agent/loading.py:94>), [agent/loading.py:load_ifc_config](<C:/agents/secure-persistent-agent/agent/loading.py:105>), [agent/execution/executor.py:AgentExecutor.__post_init__](<C:/agents/secure-persistent-agent/agent/execution/executor.py:46>), [dsl/config.py:load_runtime_config](<C:/agents/secure-persistent-agent/dsl/config.py:60>).

The query label is passed separately to `DSLRuntime.run`; it is not part of that config loader's full label-membership validation. An invalid query label may fail when lattice operations compare it. Execution timeouts reject booleans and nonpositive values but are parsed using `int(...)`, allowing some values coercible to integers rather than requiring an already typed JSON integer.

If no import registry is supplied, `AgentExecutor` creates placeholder import paths while supplying callable overrides. That works for in-process mode because override callables are used; it does not supply valid Docker transport imports.

## CLI session and outputs

The `agent-cli` entry point is `cli.app:main`; root `main.py` only prints a greeting. CLI construction loads `.env`, creates planner/q-LLM/optional embedding clients, loads tool schema JSON and implementation module/file, constructs one agent, seeds optional artifacts, then runs one query or an interactive loop.

Interactive mode keeps the same agent across lines. Blank input is ignored; `exit`/`quit` ends the loop. A single query exits zero on `result.succeeded`, otherwise one. Interactive mode exits zero when the user quits regardless of preceding individual failures.

Sources: [cli/app.py:main](<C:/agents/secure-persistent-agent/cli/app.py:208>), [cli/app.py:_run_query](<C:/agents/secure-persistent-agent/cli/app.py:156>), [cli/app.py:build_parser](<C:/agents/secure-persistent-agent/cli/app.py:22>), [main.py:main](<C:/agents/secure-persistent-agent/main.py:1>).

The CLI passes max-token settings to planning stages, not automatically to every q-LLM call; q-LLM options flow through its separate configuration/client defaults. Unlike benchmark parsers, the CLI does not expose the same reasoning-effort and mapping threshold/candidate options.

`load_tool_implementations` matches schema names to callable attributes in a module. File-based loading registers a stable `agent_tool_impls` module in `sys.modules` so Docker transport can locate `__file__`. The default demo tools are fake web/filesystem operations over canned dictionaries. They do not search the real web or read the user's disk. `web_search` uses Python `hash(query)` for URL seeds, so “deterministic” fake results are stable only under the relevant hash-seed/process assumptions.

Sources: [agent/loading.py:load_tool_implementations](<C:/agents/secure-persistent-agent/agent/loading.py:60>), [cli/config/tool_impls.py:web_search](<C:/agents/secure-persistent-agent/cli/config/tool_impls.py:41>), [cli/config/tool_impls.py:read_local_file](<C:/agents/secure-persistent-agent/cli/config/tool_impls.py:62>).

`write_dump_file` overwrites a JSON file containing current query, completed session query summaries, and serialized `AgentResult`. It is a diagnostic dump, not automatic full artifact-store serialization/restore. Final CLI output can show raw successful variables, and dump serialization includes variables/traces. Display redaction does not redact these diagnostic channels.

Sources: [cli/runtime_io.py:write_dump_file](<C:/agents/secure-persistent-agent/cli/runtime_io.py:75>), [cli/runtime_io.py:print_agent_cli_result](<C:/agents/secure-persistent-agent/cli/runtime_io.py:343>), [cli/seed.py:seed_persistence](<C:/agents/secure-persistent-agent/cli/seed.py:6>).

## Key Takeaways and Questions

There are distinct text, structured, and embedding capabilities. Quarantine limits tools/context exposure, but neither guarantees factual correctness nor upgrades labels. Defaults and path resolution determine whether meaningful policy distinctions exist.

**Does the structured helper know the entire plan?** The standard adapter sends only a fixed instruction plus that step's prompt/inputs/schema. A caller can include additional data explicitly in the step, but the full plan is not automatically attached.

**Does local q-LLM enforcement check every schema constraint?** No. It checks root object shape and required keys; tool schemas use full JSON Schema validation.

**What does `--no-ifc` actually bypass?** It omits suite IFC config and uses a single-label permissive configuration. Parsing, scope validation, and the static pass still execute.

**Will a missing relative IFC path reliably fail closed?** No. It can resolve to no config and activate defaults. A nonexistent absolute path raises while being read.

**Is `LocalLLM` an offline model?** No. It is a simple echo-like fallback, normally unsuitable for generating a valid useful plan.
