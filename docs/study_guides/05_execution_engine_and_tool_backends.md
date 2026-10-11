# Execution engine, schema contracts, traces, and tool backends

Related: [DSL](03_dsl_representations_and_validation.md), [IFC](04_information_flow_control.md), [mapping](07_abstract_tools_and_concrete_mapping.md), [persistence](06_persistence_and_cross_query_state.md).

## Runtime versus interpreter

`DSLRuntime` orchestrates configuration, parsing, scope validation, static IFC, registry setup, display rewrite selection, interpretation, and final result construction. `PlanExecutor` implements value semantics and concrete invocation. Keeping these roles separate matters: `PlanExecutor.execute` can be called directly without automatic IFC/scope validation; the checked production path is `DSLRuntime.run`.

`AgentExecutor` adds the agent-specific bridge: it constructs config from catalog/persistence, supplies host callables, and persists artifacts only after the runtime returns normally.

Sources: [dsl/runtime.py:DSLRuntime.run](<C:/agents/secure-persistent-agent/dsl/runtime.py:92>), [dsl/executor.py:PlanExecutor.execute](<C:/agents/secure-persistent-agent/dsl/executor.py:269>), [agent/execution/executor.py:AgentExecutor.execute](<C:/agents/secure-persistent-agent/agent/execution/executor.py:153>).

## Interpreter state and recursive control flow

One call creates four mutable collections: `variables`, `display_outputs`, `trace`, and `persisted_artifacts`. `variables` begins as a shallow copy of optional initial variables. A nested `run(step_list)` closes over these collections.

- Retrieve loads a value directly from `ReferenceStore` and binds it. It does not copy the payload or create a new persisted artifact.
- Display recursively resolves its array and appends that array as one output batch. Its trace stores the unresolved/re-written item structure, not a separate resolved display snapshot.
- Condition evaluates its predicate, records branch size, and recursively runs the selected child list in a separate variable environment. The trace does not store an explicit true/false Boolean.
- Loop requires the collection to resolve to a Python list. Each iteration creates a separate variable environment with the item binding and runs the body. After all iterations it appends an iterations-count event. Empty lists run no body; tuples are rejected as loop collections even though attribute indexing accepts tuples.

Each branch or iteration starts from a shallow copy of the enclosing variable environment and restores that environment on exit, including exceptional exits. Branch/body-local bindings and loop items do not remain in final variables. Display outputs, trace events, and artifact descriptors accumulate across these scopes. Trace step indices restart in nested lists; `step_id` is the reliable plan correlation key. A loop body uses the same step ID on every iteration.

If the body runs three times, its events precede the loop's summary event. A condition event precedes its chosen child events. IFC redaction events are prepended later by the outer runtime, including redactions for branches that never ran.

## Tool execution pipeline

For a tool step, the precise order is:

```mermaid
flowchart LR
    REF[Resolve DSL inputs] --> AI[Validate abstract inputs if schema exists]
    AI --> IM[Run input mapping if configured]
    IM --> CI[Validate concrete inputs]
    CI --> CALL[Registry calls concrete backend]
    CALL --> CO[Validate concrete output]
    CO --> OM[Run output mapping if configured]
    OM --> AO[Validate abstract output if schema exists]
    AO --> B[Bind abstract result; append descriptor and trace]
```

This pipeline also runs in concrete mode, where mapping is empty and the abstract registries normally are empty. Concrete arguments must be dictionaries; the tool is invoked with keyword expansion.

`_resolve_tool_mapping` returns the tool's own name in concrete mode. In abstract mode it requires a mapping dictionary with a nonempty `concrete_tool`. The interpreter does not silently dispatch an unbound abstract name.

Sources: [dsl/executor.py:PlanExecutor._resolve_tool_mapping](<C:/agents/secure-persistent-agent/dsl/executor.py:179>), [dsl/executor.py:PlanExecutor._map_tool_inputs](<C:/agents/secure-persistent-agent/dsl/executor.py:190>), [dsl/executor.py:PlanExecutor._map_tool_output](<C:/agents/secure-persistent-agent/dsl/executor.py:244>).

### Schema enforcement

`_validate_schema` skips an empty schema. Otherwise it selects the validator from `jsonschema.validators.validator_for`, checks the schema itself, collects instance errors, sorts them by path, and raises a stage-specific exception containing tool/step/schema/value/errors. It enforces nested types, required fields, array element contracts, and configured additional-property restrictions according to the selected JSON Schema draft.

A malformed configured schema raises a general DSL execution error. A well-formed schema violated by a value raises an abstract/concrete input/output schema subclass. These are distinct from a concrete call raising inside the registry.

Source: [dsl/executor.py:PlanExecutor._validate_schema](<C:/agents/secure-persistent-agent/dsl/executor.py:131>).

Important timing: input validation happens before side effects; **output validation happens after the call**. If a payment tool performs the transfer then returns a malformed object, the query reports `schema_failed`, but the transfer is not undone. A failed output mapping has the same side-effect timing issue.

When no abstract output schema is available, the metadata schema falls back to the concrete schema. The actual abstract-output validation call still receives the raw abstract schema (often empty), so the fallback metadata schema is not an extra second validation of the mapped output.

## Worked abstract invocation

Suppose an abstract `fetch_notice` accepts `{"document":"bill.txt"}` and returns `{"content":string}`. Its concrete binding is `read_file`, accepting `{"path":string}` and returning `{"result":string}`.

```python
def input_mapping(document):
    return {"path": document}

def output_mapping(result):
    return {"content": result["result"]}
```

The interpreter resolves `document`, validates the abstract object, maps it to `path`, validates the concrete object, calls `read_file`, validates `{"result":...}`, maps to `{"content":...}`, validates that abstract object, and binds it to the step's output variable.

The trace stores the planner's tool name, concrete name, original reference-bearing `inputs`, resolved `concrete_args`, and **mapped abstract result**. Its result is not necessarily the raw concrete tool result. The benchmark reconstructs concrete calls using the concrete name/args, while tool-result transcript text comes from this trace result.

IFC labels came from the concrete tool policy applied to the original represented input references before this code ran. There is no separate field-level label for `content` or inspection of this mapping's semantic correctness.

## Artifact descriptors and successful return

After a successful tool/q-LLM step, the interpreter appends an artifact descriptor:

```text
output_var: output variable name
artifact_id: "<output>:<step_id>"
value: deep copy of this invocation's output
metadata: source, step_id, output_var, intent, output_semantics, schema, reference
tool metadata also includes concrete_schema
```

Each descriptor captures its own output value. `AgentExecutor._persist_artifacts` pairs that snapshot with `IFCResult.step_output_labels[step_id]`, independently of the final variable environment. Only executed tool/q-LLM steps produce descriptors. Repeated loop invocations use the same artifact ID, so persistence retains the last invocation under that ID.

`DSLRuntimeResult` returns `status="executed"`, an IFC result containing enclosing-scope labels, per-step output labels, and redactions, an outputs dictionary containing display/variables/descriptors/redactions, and trace. It omits the verifier's rewritten plan from its returned IFC object; `AgentResult.plan` is the original generated plan. To understand actual redacted displays, inspect display outputs and redaction events, not just that plan.

## Failure traces and partial work

Only the registry invocation is inside the tool-call exception handler. If it raises, the interpreter appends a failure tool row including concrete args, `result=None`, and error text, then raises `ToolExecutionError` with a trace snapshot. q-LLM call failures are similarly captured and wrapped in `QLLMExecutionError`.

Reference-resolution errors, schema failures, mapping failures, and predicate type errors occur outside those call-level handlers. `Agent.run` can return empty trace for them even after prior tools ran. Therefore “no trace in failure result” is not evidence that no side effect occurred. Artifact persistence waits for runtime completion, but external tools are not transactional.

Sources: [dsl/errors.py:ToolExecutionError](<C:/agents/secure-persistent-agent/dsl/errors.py:101>), [dsl/errors.py:QLLMExecutionError](<C:/agents/secure-persistent-agent/dsl/errors.py:124>), [agent/agent.py:Agent._build_failure_result](<C:/agents/secure-persistent-agent/agent/agent.py:482>).

## Tool registry and in-process mode

`ToolRegistry` maps names to callables and delegates invocation to a `ToolRunner`. Without a custom runner it uses `InProcessRunner`, which performs lookup and `tool(**inputs)`. `from_import_paths` imports `module:function`, validates the function is callable, and builds the dictionary.

`PolicyDispatchRunner` looks up `ToolExecutionConfig` by **concrete name**. Omitted execution settings select in-process mode. Timeout/network/image settings apply to Docker; in-process invocation has no enforced timeout or isolation in this code.

Sources: [dsl/registry.py:ToolRegistry](<C:/agents/secure-persistent-agent/dsl/registry.py:199>), [dsl/registry.py:InProcessRunner.run](<C:/agents/secure-persistent-agent/dsl/registry.py:32>), [dsl/registry.py:PolicyDispatchRunner.run](<C:/agents/secure-persistent-agent/dsl/registry.py:172>).

## Docker transport

Docker mode runs one ephemeral container per tool call. It requires a concrete import path, not just a callable closure. `resolve_docker_transport` imports or obtains the host module, resolves `module.__file__`, mounts each unique source file read-only under `/app/mounted_tools/mounted_tool_N.py`, and remaps registry entries to those names.

The dispatched single-tool path supplies only that tool's module. It does not automatically mount a package hierarchy, sibling modules, host files referenced by the function, installed host dependencies, or a closure's environment. A mounted tool file with relative imports or agent-package imports can therefore fail in the minimal image.

`DockerRunner.run` serializes `{"tool_name":...,"inputs":...}` and constructs the subprocess argument list with:

- `docker run --rm -i`;
- selected network (default `none`);
- read-only root filesystem;
- user `65532:65532`;
- environment JSON registry and read-only module mounts;
- configured image (default `secure-persistent-agent-tool-runner:latest`).

It captures stdout/stderr and sets the subprocess timeout. Nonzero exit, timeout, missing Docker, invalid JSON, non-object JSON, and malformed `{ok:...}` contracts become runtime errors that the interpreter wraps as tool failure. This code does not separately prove that a timed-out Docker client leaves no running container; no explicit follow-up container kill/cleanup path is implemented.

Sources: [dsl/registry.py:resolve_docker_transport](<C:/agents/secure-persistent-agent/dsl/registry.py:39>), [dsl/registry.py:DockerRunner.run](<C:/agents/secure-persistent-agent/dsl/registry.py:100>), [tool_runner/docker_tool_runner.py:main](<C:/agents/secure-persistent-agent/tool_runner/docker_tool_runner.py:49>), [Dockerfile.tool-runner:FILE](<C:/agents/secure-persistent-agent/Dockerfile.tool-runner:1>).

The container entrypoint is standard-library-only and imports no agent/DSL code. It loads the registry from `TOOL_RUNNER_REGISTRY_JSON`, reads stdin, imports the mounted callable, expands keyword inputs, and writes either `{"ok":true,"result":...}` or `{"ok":false,"error":...}`. Both application success and caught application failure return process exit code zero. The host must inspect `ok`, not just the exit code.

The image is Python 3.12 while the host project declares Python >=3.14. A mounted module using newer syntax/features or third-party dependencies unavailable in the image may fail. Tool stdout printing can contaminate the JSON stream; the runner does not redirect arbitrary tool output to stderr.

The benchmark adapters supply stateful host closures and no real import registry; that integration is intended for in-process simulator tools. Configuring those wrappers for Docker does not transparently serialize the simulator environment.

## Key Takeaways and Questions

Remember the four schema checkpoints around mapping/invocation and that output checks follow side effects. Runtime variables, traces, and artifacts have different capture semantics. Docker isolates concrete invocation, while mapping code executes on the host.

**Why are both abstract and concrete schemas checked?** They bound separate contracts: the planner-facing API and the concrete implementation-facing API. A mapping can satisfy one and violate the other.

**Can an output schema failure roll back the concrete call?** No. The concrete function has already returned after any side effects; there is no compensation transaction.

**Why can a loop persist only its last result?** Each descriptor captures its invocation's value, but body invocations reuse the same output/step ID. Repeated puts overwrite the same artifact ID, retaining the last invocation.

**Does Docker execute generated input mappings?** No. Mappings compile/run in `PlanExecutor` on the host before/after concrete registry calls. Only the concrete tool invocation is containerized.

**Why does a zero-exit Docker tool runner still indicate failure?** Caught tool errors are encoded as `ok:false` with exit zero; the host reads that JSON contract.
