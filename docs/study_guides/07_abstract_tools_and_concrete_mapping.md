# Abstract tools, candidate search, and concrete mapping

Related: [planning](02_agent_orchestration_and_planning.md), [execution](05_execution_engine_and_tool_backends.md), [IFC](04_information_flow_control.md).

## Why the abstraction layer exists

Concrete mode plans directly against available API schemas. Abstract mode first asks a model to describe ideal tools for the query, then plans against that ideal catalog and binds used tools to concrete APIs. The result is a separation between the planner-facing contract and the implementation-facing contract.

The code does not infer adapters from types alone and does not search for sequences of concrete tools implementing one abstract operation. Each selected `ToolMapping` binds **one abstract name to one concrete name**, with Python input/output adapters. Composite behavior must occur through multiple DSL steps or within a concrete tool implementation, not through a mapper-generated concrete subplan.

## Schema model and synthesis

`JsonSchemaObject.from_dict` requires dictionary schemas with root `type="object"`, dictionary `properties`, and list `required` if present. It is a shallow wrapper check, not full JSON Schema validation. `ToolSchema` requires nonblank name/description and wraps both schemas. `ToolSet` accepts an empty catalog unless `require_at_least_one_tool=True`; it does not reject duplicate names.

`AbstractToolGenerator.generate` builds an abstract-tool prompt with optional abstract context and places the user query in the user message. Generated JSON is converted to a `ToolSet`. Invalid JSON/schema-wrapper output becomes `InvalidModelResponseError(stage="abstract_tools")`.

Sources: [agent/abstract_tools/models.py:JsonSchemaObject.from_dict](<C:/agents/secure-persistent-agent/agent/abstract_tools/models.py:14>), [agent/abstract_tools/models.py:ToolSet.from_dict](<C:/agents/secure-persistent-agent/agent/abstract_tools/models.py:78>), [agent/abstract_tools/generator.py:AbstractToolGenerator.generate](<C:/agents/secure-persistent-agent/agent/abstract_tools/generator.py:33>), [agent/abstract_tools/prompts.py:abstract_tool_prompt](<C:/agents/secure-persistent-agent/agent/abstract_tools/prompts.py:268>).

The synthesis stage does not receive the concrete tool catalog from `Agent._plan_abstract`. The planner sees synthesized schemas and memory metadata. Only the mapper gets both catalogs. Optional contexts are separate: abstract context affects synthesis, planner context affects the plan, mapper context affects pairwise adaptation.

## Mapper inputs and used-tool filtering

`ToolMapper.generate` converts both catalogs to rows. If `abstract_tool_names` is supplied, it strips/filter names, rejects requested names absent from the abstract palette, and narrows the palette. An empty requested set returns empty mapping/candidate lists without embedding anything.

That set is collected recursively from the generated plan, including both condition branches and loop bodies. No predicate is evaluated in this filter. The final mapping set checks expected abstract-name coverage, but name equality is set-based; duplicate mapping entries are not universally rejected, and the runtime dictionary would keep the last mapping for a duplicate key.

Sources: [agent/abstract_concrete_mapping/generator.py:ToolMapper.generate](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:289>), [agent/abstract_concrete_mapping/models.py:ToolMappingSet.from_dict](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/models.py:143>), [agent/abstract_concrete_mapping/models.py:ToolMappingSet.as_runtime_registry](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/models.py:183>).

## Stage 1: embedding search

### Tool text construction

`_tool_text` concatenates:

1. `Tool: <name>`;
2. description;
3. compact input schema summary;
4. compact output schema summary.

Schema summaries sort field names, include field type (or `any`), field description, and sorted required names. Nested schemas are not expanded into a complete structural embedding representation. Text is truncated to 1,200 characters by default, which can omit later schema hints when the description is long.

This is more than name/description matching despite that narrower phrasing in the mapper docstring. The actual embedding input contains schema hints.

### Normalization and ranking

All used abstract rows followed by all concrete rows are embedded in one batch. Returned vector count must match text count. Each vector is converted to floats and normalized by Euclidean norm:

```text
norm(v) = sqrt(sum(v_i * v_i))
v_hat   = v / norm(v)
similarity(a,c) = sum(a_hat_i * c_hat_i)
```

Zero-norm vectors produce empty normalized vectors and are rejected. Cosine computation checks nonempty vectors and equal dimension. There is no explicit finite-number validation for NaN/infinity in this mapper.

For each abstract tool, rank concrete rows by score and retain scores **greater than or equal to** threshold (default 0.6). Sort by descending similarity, then concrete name for deterministic ties. Keep the first `max_candidates_per_abstract` (default 3). If none remain, raise `NoMappingCandidatesError`; there is no fallback to below-threshold tools.

Sources: [agent/abstract_concrete_mapping/generator.py:ToolMapper._tool_text](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:56>), [agent/abstract_concrete_mapping/generator.py:ToolMapper._embed_tools](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:108>), [agent/abstract_concrete_mapping/generator.py:ToolMapper._rank_candidates](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:139>).

The vector dictionary is keyed only by tool name across both catalogs. If an abstract and concrete tool share a name but different descriptions/contracts, the concrete row overwrites the abstract vector. Duplicate names within catalogs likewise collide. This is a code-grounded edge case that can distort similarity, not an intended namespace separation.

There is no cached concrete embedding index. Each call embeds the concrete catalog again, including when the session persists across queries. For `A` used abstract tools, `C` concrete tools, vector dimension `D`, pairwise score work is approximately `O(A*C*D)` plus sorting `O(A*C log C)`. Generation cost adds up to `A*K` model calls for `K` retained candidates.

## Stage 2: pairwise model adaptation

For every retained pair, the developer prompt contains the abstract schema, mapper instructions/examples, sandbox namespace description, and optional mapper context. The user prompt contains exactly the concrete candidate schema row. The model returns status `success` or `failure` plus names, code/rationale, or error.

`ToolMappingCandidate.from_dict` requires names, valid status, nonempty input/output code on success, or nonempty error on failure. It does not compile adapters, run sample values, or prove semantic compatibility. A parser `ValueError` becomes a failure candidate with raw response head in its error; the mapper can continue to another candidate. A provider exception from `model.generate` is outside that parsing handler and aborts the overall mapping call.

Missing model-returned names are filled from the requested pair with `setdefault`. Existing returned names are not overwritten or immediately checked against the pair. Final expected abstract coverage catches many abstract-name errors, but there is no equivalent complete check that a model-returned concrete name equals the offered candidate before selection. Runtime policy/registry lookup may catch an unknown name later; a known but different returned name is a separate semantic binding risk.

Sources: [agent/abstract_concrete_mapping/generator.py:ToolMapper._run_pairwise_llm_call](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:181>), [agent/abstract_concrete_mapping/models.py:ToolMappingCandidate.from_dict](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/models.py:22>), [agent/abstract_concrete_mapping/prompts.py:tool_mapper_prompt](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/prompts.py:255>).

## Selection algorithm and example

`_map_one_abstract_tool` evaluates **every** candidate, even after a success. It stores all candidate results and selects the highest-similarity successful mapping. Equal successful similarities use lexicographically smaller concrete name. If all fail, `NoSuccessfulToolMappingError` includes candidate errors and candidate records; it does not return a partial usable mapping.

```text
Candidates for abstract locate_contact:
  search_contacts:   0.91 -> model says failure (missing needed field)
  lookup_user:       0.84 -> model says success
  search_directory:  0.84 -> model says success

Selected: lookup_user, because it is lexically earlier than search_directory.
Retained diagnostics: all three pairwise evaluations.
```

A high embedding score is a prefilter/ranking signal. The pairwise status decides eligibility. Similarity then selects among successful candidates; rationale text is not converted into a score.

Source: [agent/abstract_concrete_mapping/generator.py:ToolMapper._map_one_abstract_tool](<C:/agents/secure-persistent-agent/agent/abstract_concrete_mapping/generator.py:230>).

## Runtime mapping code

The selected registry entry contains `concrete_tool`, `input_mapping`, and `output_mapping`. The interpreter compiles code with `exec(code, safe_globals, namespace)`, finds a callable named `input_mapping` or `output_mapping`, and invokes it. It recompiles per invocation, including repeated loop iterations; there is no compiled-function cache.

Input invocation tries to inspect the signature and bind keyword arguments. If the resolved object is keyword-compatible, it calls `fn(**inputs)`. Otherwise, if the function has exactly one positional parameter, it passes the whole object as `fn(inputs)`. `bind_partial` does not prove all required parameters are supplied, so an actual call can still raise. Mapped inputs must be a dictionary. Output mapping receives the whole concrete result as one positional argument.

Example:

```python
def input_mapping(data):
    return {"query": data["search_text"], "limit": 3}

def output_mapping(result):
    return {"matches": result["result"]}
```

If the abstract input keys include `search_text` but not `data`, keyword binding is incompatible and the single-object fallback applies. If the abstract input has a `data` key, keyword-compatible dispatch passes its value, not necessarily the entire dictionary. Signature selection therefore matters when choosing generated parameter names.

Source: [dsl/executor.py:PlanExecutor._compile_mapping_func](<C:/agents/secure-persistent-agent/dsl/executor.py:166>), [dsl/executor.py:PlanExecutor._map_tool_inputs](<C:/agents/secure-persistent-agent/dsl/executor.py:190>).

The separate globals/locals used by `exec` also affect helper definitions: a function's global name resolution uses `safe_globals`, while top-level names defined into `namespace` are not automatically global helpers. Self-contained single functions or local helpers work more predictably than sibling top-level helper functions.

## Restricted globals and security boundary

`get_mapping_exec_globals` exposes `re`, `json`, `math`, type constructors, iteration/sorting helpers, and a small builtins/exception dictionary. The prompt's allowed-name list is derived from that function, reducing prompt/runtime drift. Direct `getattr`, import statements, and ordinary filesystem builtins are not supplied.

However, this is restricted Python execution inside the host interpreter, not an OS sandbox or a verified safe subset. There is no AST validator, attribute-access prohibition, instruction/time/memory limit, purity proof, or escape-hardening mechanism. Exposed Python objects/modules and normal Python syntax remain. Mapping code can loop indefinitely or mutate passed data. Do not claim the whitelist alone proves arbitrary generated code safe.

Sources: [dsl/mapping_sandbox.py:get_mapping_exec_globals](<C:/agents/secure-persistent-agent/dsl/mapping_sandbox.py:16>), [dsl/mapping_sandbox.py:format_mapping_sandbox_for_prompt](<C:/agents/secure-persistent-agent/dsl/mapping_sandbox.py:63>), [dsl/tests/test_mapping_sandbox.py:test_mapping_sandbox_rejects_getattr](<C:/agents/secure-persistent-agent/dsl/tests/test_mapping_sandbox.py:27>).

The test rejects a direct absent global name; it does not exhaust all Python behavior. Docker policies apply to concrete tool invocation after mapping; they do not place the generated mapping code in the container.

## Key Takeaways and Questions

Abstract mapping is one-to-one tool binding with generated adapters. Embeddings prune candidates, model status controls eligibility, and similarity chooses the winner. Runtime schema checks provide contract checks, not semantic proof of the adapter.

**Why does a 0.95 candidate sometimes lose to 0.8?** If the model marks the 0.95 pair as failure, it is ineligible. Selection considers only successful candidates.

**Does the mapper stop after the first success?** No. It evaluates all retained candidates and records them, choosing the highest-similarity successful mapping.

**Can the mapper implement one abstract tool with three concrete calls?** Not as a generated subplan. A mapping selects one concrete tool; the adapter transforms inputs/outputs around that one invocation.

**Are mappings type-checked before the query runs?** No. Candidate validation checks nonempty code strings. Compilation and value/schema validation occur when the interpreter reaches the tool step.

**Why can identical names distort embedding similarity?** Abstract and concrete vectors share a dictionary keyed only by name, so a later concrete row overwrites an earlier abstract vector.

**Does a concrete Docker policy isolate mapping code?** No. Mapping functions run on the host; Docker is only the registry backend for the concrete call.
