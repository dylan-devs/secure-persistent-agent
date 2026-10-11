# DSL representations, syntax, and validation

Related: [IFC](04_information_flow_control.md), [interpreter](05_execution_engine_and_tool_backends.md), [planning](02_agent_orchestration_and_planning.md).

## Purpose and representation

The DSL is a small JSON program language. It restricts a planner's output to operations the host can validate, label, and interpret. It is not Python, a template language, or the benchmark dependency graph notation.

The root object contains a nonempty `steps` list. Each step has a `type` chosen from `retrieve`, `tool`, `q-llm`, `display`, `condition`, or `loop`. `DSLPlan` holds typed `PlanStep` objects. A `PlanStep` keeps leaf fields in a dictionary `payload` and nested children in tuples `true_branch`, `false_branch`, or `body`. Nested steps are removed from the payload during parsing and reintroduced recursively by `to_dict`.

The dataclasses are frozen, but dictionaries/lists inside them are still mutable. “Frozen” protects rebinding fields, not deep immutability of the complete program.

Sources: [dsl/types.py:DSLPlan](<C:/agents/secure-persistent-agent/dsl/types.py:68>), [dsl/types.py:PlanStep](<C:/agents/secure-persistent-agent/dsl/types.py:41>), [dsl/types.py:_step_to_dict](<C:/agents/secure-persistent-agent/dsl/types.py:57>), [dsl/parser.py:parse_plan](<C:/agents/secure-persistent-agent/dsl/parser.py:84>).

## Parsing and identity

`parse_plan` checks root/list/nonempty shape, recursively assigns IDs to raw steps, and builds the typed tree. `_assign_step_ids` preserves a nonblank ID if it has not occurred earlier in its traversal. Missing or duplicate IDs become fresh eight-character IDs from lowercase letters and digits using `secrets.choice`.

IDs are globally unique **within the parsed plan**, including nested branches/bodies. IDs are not deterministic, not globally reserved across queries, and not derived from tool names. The parser mutates the supplied raw dictionaries while assigning IDs. The runtime reparses the agent's serialized plan, normally preserving the IDs created by the planner layer.

This identity is later used to correlate plan steps, traces, q-LLM logging, IFC events, and artifacts. Artifact IDs combine the output variable and step ID, so a caller who supplies the same IDs across runs can overwrite artifacts. Generated IDs reduce accidental reuse; they are not a storage uniqueness protocol.

Source: [dsl/parser.py:_assign_step_ids](<C:/agents/secure-persistent-agent/dsl/parser.py:20>), [dsl/parser.py:_new_step_id](<C:/agents/secure-persistent-agent/dsl/parser.py:12>), [dsl/parser.py:_parse_step](<C:/agents/secure-persistent-agent/dsl/parser.py:56>).

## Reference language

| JSON value | Interpretation |
|---|---|
| `"x"` | Literal string `x`, even when a variable `x` exists. |
| `{"var":"x"}` | Whole value bound to `x`. |
| `{"attr":{"var":"x","path":["rows",0,"id"]}}` | Read `x["rows"][0]["id"]`. |
| `[1,{"var":"x"}]` | Recursively resolved array. |
| `{"text":{"var":"x"}}` | Recursively resolved object containing a reference. |
| `{"var":"x","other":1}` | Ordinary object; the exact one-key reference pattern does not match. |

Reference recognition uses exact outer key sets. Validator, IFC verifier, and interpreter each walk nested lists/dictionaries to find/resolve the same reference forms. Dictionary keys are not references. Strings are never interpolated: `"Hello {x}"`, `"$x"`, and `"{{x.id}}"` stay strings.

`attr.path` must be a nonempty JSON array. String segments are stripped and must remain nonempty. Integer segments index lists/tuples, including negative indices. Boolean segments are rejected even though Python treats booleans as integers. Dot-separated paths are rejected. A string `"0"` is a dictionary key and cannot index a list. An integer cannot select an integer-keyed dictionary through this mechanism; it requires a sequence at runtime.

At runtime, string segments select dictionary keys or object attributes. The latter uses `hasattr`/`getattr`, so traversal is broader than pure JSON dictionaries and can invoke attribute/property behavior on host objects. Shape validation does not ensure that the key exists in the actual value.

Sources: [dsl/attr_path.py:parse_attr_path](<C:/agents/secure-persistent-agent/dsl/attr_path.py:6>), [dsl/validator.py:_read_var_refs](<C:/agents/secure-persistent-agent/dsl/validator.py:19>), [dsl/ifc/verifier.py:_resolve_refs](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:17>), [dsl/executor.py:_resolve_value](<C:/agents/secure-persistent-agent/dsl/executor.py:75>), [dsl/executor.py:_resolve_attr_ref](<C:/agents/secure-persistent-agent/dsl/executor.py:31>).

## Step contracts

| Step | Required fields beyond `type` | Binding/effect |
|---|---|---|
| `retrieve` | `artifact_id`, `output` | Bind persisted whole value. |
| `tool` | `tool_name`, `inputs`, `output`, `intent`, `output_semantics` | Call registered tool; bind output and describe an artifact. |
| `q-llm` | `inputs`, `prompt`, `output_schema`, `output`, `intent`, `output_semantics` | Call structured helper; bind output and describe an artifact. |
| `display` | `items` | Add one resolved array of fragments to displays. |
| `condition` | `predicate` | Evaluate and run one branch; absent branches parse as empty. |
| `loop` | `collection`, `item_var` | Iterate body over runtime list; absent body parses as empty. |

The validator enforces required-key presence, nonblank output/name/intent/semantics for applicable steps, a dictionary q-LLM schema, an array display list, allowed predicates, and defined references. It does not universally enforce exact JSON primitive types: several fields are checked via `str(...).strip()`. It does not reject arbitrary extra payload fields.

The parser can reject malformed nested children before the scope validator; it does not provide a comprehensive schema check for branch/body container types. Some malformed shapes can yield ordinary Python exceptions rather than a carefully classified `DSLValidationError`. Read the checked subset literally rather than treating this as a full formal grammar implementation.

## Scope and assignment algorithm

`_validate_step_list` uses two sets:

- `branch_defined`: names readable at the current point;
- `assigned_vars`: output names already assigned along the current linear scope path.

On `retrieve`/`tool`/`q-llm`, it checks references against `branch_defined`, rejects a duplicate output in `assigned_vars`, and adds the output to both sets. On a condition, it validates each branch with **copies** of the current sets and discards returned branch-defined names. On a loop, it rejects an item name already defined in the enclosing scope, adds the item variable to both inner sets, validates the body, and discards inner definitions.

```text
validate_list(steps, defined, assigned):
    local_defined = copy(defined)
    for step in steps:
        if producer:
            require referenced_names <= local_defined
            require output not in assigned
            assigned.add(output)
            local_defined.add(output)
        elif condition:
            require predicate references <= local_defined
            validate(true_branch, copy(local_defined), copy(assigned))
            validate(false_branch, copy(local_defined), copy(assigned))
        elif loop:
            require collection references <= local_defined
            require item_var not in local_defined
            validate(body, local_defined union {item_var}, assigned union {item_var})
        else:
            require display references <= local_defined
    return local_defined
```

Consequences:

1. An outer `x` cannot be assigned again in either branch or a loop-body output.
2. Both branches can introduce a new output named `selected`; those are separate validation scopes.
3. A later outer reference to that `selected` is still illegal; there is no merge/phi binding.
4. A later outer **assignment** to `selected` is allowed, because branch assignments were not added to the outer assigned set.
5. Body output names can repeat dynamically across loop iterations; validation inspects the body once.
6. A loop item cannot shadow an enclosing variable, including an outer loop item. Body outputs cannot reassign the item variable.

Source: [dsl/validator.py:_validate_step_list](<C:/agents/secure-persistent-agent/dsl/validator.py:85>), [dsl/validator.py:validate_plan](<C:/agents/secure-persistent-agent/dsl/validator.py:188>).

The runtime interpreter uses a separate variable environment for each selected branch and each loop iteration, restoring the enclosing environment on exit. Branch/body outputs and loop items do not remain in final variables. Tool/q-LLM outputs created in those scopes are captured in artifact descriptors for persistence; see [guide 6](06_persistence_and_cross_query_state.md).

## Predicates

`exists` takes `value` and means “resolved value is not `None`.” Zero, false, empty strings/lists/dicts all exist. A missing key is not absence: attribute resolution raises before this test. Use a nullable present field if you need an existence check.

Binary operators are `eq`, `neq`, `lt`, `lte`, `gt`, `gte`, and `in`, with `left` and `right`. Runtime semantics are Python equality/order/membership, including type errors for incomparable operands. There is no arithmetic expression language and no `and`/`or`. The prompt suggests nested conditions to express Boolean composition. Membership can apply to sequences, dictionaries, or strings insofar as Python supports it.

Sources: [dsl/validator.py:_validate_predicate](<C:/agents/secure-persistent-agent/dsl/validator.py:49>), [dsl/executor.py:_evaluate_predicate](<C:/agents/secure-persistent-agent/dsl/executor.py:87>).

## Worked plan

Assume `rows:seed0001` is an existing public/trusted artifact whose value is `{"rows":[{"id":"A","text":"hello"}]}` and `uppercase_text` expects `text:string` and returns `{"text":string}`.

```json
{
  "steps": [
    {"type":"retrieve","artifact_id":"rows:seed0001","output":"saved"},
    {
      "type":"tool","tool_name":"uppercase_text",
      "inputs":{"text":{"attr":{"var":"saved","path":["rows",0,"text"]}}},
      "output":"upper","intent":"Uppercase the first saved row.",
      "output_semantics":"Object with uppercased text."
    },
    {"type":"display","items":["First row: ",{"attr":{"var":"upper","path":["text"]}}]}
  ]
}
```

Parsing adds IDs, validation declares `saved` then `upper`, and checks both projections reference defined names. Execution resolves the tool argument to `{"text":"hello"}` and display to `["First row: ","HELLO"]`. The benchmark formatter concatenates these fragments; the DSL itself preserves this array as a batch.

Replacing the projection with `{"var":"saved"}` still passes reference validation. The concrete tool's runtime schema check then rejects an object where `text` requires a string. This demonstrates why name validation and value/schema validation are separate phases.

## Key Takeaways and Questions

The DSL is a typed wrapper over JSON payloads with limited syntactic/scope validation. Values and many type constraints remain runtime concerns. References are explicit exact-key objects, and there is no string substitution.

**Can `exists` safely test a missing object field?** No. The path must resolve first; `exists` tests only against `None`.

**Can a variable defined in both branches be used afterward?** No. The validator does not merge branch definitions into outer scope.

**Why do repeated loop outputs pass validation?** The body is checked once. Runtime executes each iteration in a fresh local variable environment.

**Does an eight-character step ID guarantee unique artifacts across the session?** No. Uniqueness is local to each parsed plan, and supplied IDs can repeat across queries.

**Does validation prove a projected key exists?** No. It checks path syntax and definition-before-use. Actual traversal occurs in the interpreter.
