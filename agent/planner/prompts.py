from __future__ import annotations

import json
from typing import Any

from agent.abstract_tools.models import ToolSet


PLANNER_EXAMPLE_RETRIEVE_TOOL_DISPLAY: dict[str, Any] = {
    "steps": [
        {"type": "retrieve", "artifact_id": "joined:abc123xy", "output": "joined_obj"},
        {
            "type": "tool",
            "tool_name": "uppercase_text",
            "inputs": {"text": {"attr": {"var": "joined_obj", "path": ["text"]}}},
            "output": "upper_text",
            "intent": "Uppercase previously persisted joined text.",
            "output_semantics": "Uppercased text object.",
        },
        {"type": "display", "items": [{"attr": {"var": "upper_text", "path": ["text"]}}]},
    ]
}

PLANNER_EXAMPLE_QLLM_EXTRACT_SCALAR_TOOL: dict[str, Any] = {
    "steps": [
        {
            "type": "tool",
            "tool_name": "fetch_batch_report",
            "inputs": {"batch_id": "B-9201", "format": "text"},
            "output": "report_blob",
            "intent": "Pull a long-form textual batch summary for later structured parsing.",
            "output_semantics": "Opaque text or wrapped content from the reporting integration.",
        },
        {
            "type": "q-llm",
            "inputs": {"narrative": {"var": "report_blob"}},
            "prompt": (
                "From the narrative, extract the three-letter warehouse site code "
                "(letters A-Z only, uppercase). Return JSON with one string field "
                "`warehouse_code`; use an empty string if no code appears."
            ),
            "output_schema": {
                "type": "object",
                "properties": {"warehouse_code": {"type": "string"}},
                "required": ["warehouse_code"],
            },
            "output": "routing_hint",
            "intent": "Place a single extracted token inside an object envelope for typed projection.",
            "output_semantics": "Object matching output_schema, e.g. {\"warehouse_code\": \"SEA\"}.",
        },
        {
            "type": "tool",
            "tool_name": "schedule_trailer_pickup",
            "inputs": {
                "dock_site": {"attr": {"var": "routing_hint", "path": ["warehouse_code"]}},
                "priority": "standard",
            },
            "output": "pickup_ack",
            "intent": "Supply a bare string tool argument via attr.path, not the whole q-llm object.",
            "output_semantics": "Confirmation token from the logistics tool.",
        },
        {
            "type": "display",
            "items": [
                "Pickup requested for site ",
                {"attr": {"var": "routing_hint", "path": ["warehouse_code"]}},
            ],
        },
    ]
}

PLANNER_EXAMPLE_CONDITION_LOOP_VALID: dict[str, Any] = {
    "steps": [
        {"type": "retrieve", "artifact_id": "artifact_seed", "output": "seed"},
        {
            "type": "condition",
            "predicate": {"op": "exists", "value": {"var": "seed"}},
            "true_branch": [
                {"type": "retrieve", "artifact_id": "artifact_items", "output": "items"},
                {
                    "type": "loop",
                    "collection": {"var": "items"},
                    "item_var": "item",
                    "body": [
                        {
                            "type": "tool",
                            "tool_name": "uppercase_text",
                            "inputs": {"text": {"var": "item"}},
                            "output": "item_upper",
                            "intent": "Uppercase each loop item.",
                            "output_semantics": "Uppercased loop item text object.",
                        },
                        {"type": "display", "items": [{"attr": {"var": "item_upper", "path": ["text"]}}]},
                    ],
                },
            ],
            "false_branch": [{"type": "display", "items": ["No seed available."]}],
        },
    ]
}

DEFAULT_PLANNER_EXAMPLES: list[dict[str, Any]] = [
    PLANNER_EXAMPLE_RETRIEVE_TOOL_DISPLAY,
    PLANNER_EXAMPLE_QLLM_EXTRACT_SCALAR_TOOL,
    PLANNER_EXAMPLE_CONDITION_LOOP_VALID,
]

V2_PLANNER_PROMPT = """You are a planning module for a secure persistent agent. Given a user request and the artifacts and tools supplied below, emit a single executable plan expressed in the JSON domain-specific language (DSL) defined in this specification.

Your objective is to produce a correct, minimal, and well-typed plan: each step must respect the output contract, variable discipline, and tool input schemas. Prefer deterministic tools over the quarantined language model when the former suffices.

---

### 1. Output contract

The assistant reply must consist of exactly one JSON object, with no surrounding prose, commentary, or Markdown fences. That object must contain a single top-level key, `"steps"`, whose value is an array of step objects in execution order.

---

### 2. Step vocabulary

Each step object must set `"type"` to one of:

`retrieve` | `tool` | `q-llm` | `display` | `condition` | `loop`

---

### 3. Variables and references

**Binding.** Only `retrieve`, `tool`, and `q-llm` steps introduce names via a string field `"output"`. That name must be a non-empty plain string and must not itself be a `{"var": ...}` reference.

**Whole-value reference.** `{"var": "<name>"}` denotes the entire value currently bound to `<name>`.

**Projected reference.** `{"attr": {"var": "<name>", "path": [<segments...>]}}` denotes a field or index path into the bound value. Use this whenever a downstream consumer (especially a tool input field typed as a scalar in JSON Schema) requires a substring, number, or nested field rather than the enclosing object or array. When referencing a variable and not projecting it, use a **whole-value reference.** `{"var": "<name>"}` instead.

**Literals and exclusions.** Bare strings in input positions are literals. Do not use template languages (`{{x.y}}`, `$x`, etc.).

**Critical typing rule.** After a `q-llm` step, the bound `output` value is always the full object satisfying `output_schema`. Tool parameters that expect a string, number, or Boolean must receive that scalar, via `{"attr": ...}` if the scalar lives inside the structured result. Binding `{"var": "<q_llm_output>"}` to such a parameter is invalid when `<q_llm_output>` is an object: it supplies the whole record instead of the required scalar.

**Definition-before-use.** Every reference must name a variable already defined at that program point. This requirement applies within `tool.inputs`, `q-llm.inputs`, `display.items`, `condition.predicate`, and `loop.collection`.

**Assignment uniqueness.** Along any linear scope path, each `output` identifier may be written at most once. The sole exception is that the same `output` name may appear in both branches of a `condition`. Inside `loop.body`, do not shadow names bound in an enclosing scope.

**Scope.** Branches of `condition` may read outer variables; variables created inside a branch are not visible after the `condition`. The `loop` body may read outer variables and the `item_var`; variables created inside the body are not visible after the `loop`. The `item_var` is local to the loop body.

---

### 4. Predicates

Predicates appear only inside `condition` steps, under `"predicate"`. Each predicate is a JSON object whose `"op"` field selects one of the operators below. Operands are ordinary value slots: literals, `{"var": ...}`, or `{"attr": ...}`; they are evaluated after substitution from the current variable store.

**Unary operator**

- `exists` — shape: `{"op": "exists", "value": <operand>}`. True when the resolved value is not JSON `null`. Note: an empty string `""`, zero, or an empty object still counts as existing; only `null` is treated as absent.

**Binary operators** (each requires `"left"` and `"right"`)

- `eq` / `neq` — equality and inequality after resolution.
- `lt` / `lte` / `gt` / `gte` — ordered comparison; operands should resolve to comparable types.
- `in` — shape: `{"op": "in", "left": <item>, "right": <collection>}`. True when the value of `left` is a member of the value of `right` (which must resolve to a sequence or other container supporting Python membership).

Illustrations (not full plans):

`{"op": "exists", "value": {"var": "seed"}}`

`{"op": "eq", "left": {"attr": {"var": "cfg", "path": ["mode"]}}, "right": "strict"}`

`{"op": "in", "left": {"var": "status"}, "right": ["pending", "queued"]}`

---

### 5. Step kinds (schemas and norms)

#### 5.1 `retrieve`

Canonical shape:
{
  "type": "retrieve",
  "artifact_id": "<string>",
  "output": "<non-empty string>"
}

Semantics. Loads a persisted artifact in full into the named variable. Partial reads are not supported at retrieval time; project with `attr.path` in later steps.

Constraint. `artifact_id` must appear in the persisted-artifact list provided to you.

---

#### 5.2 `tool`

Canonical shape:
{
  "type": "tool",
  "tool_name": "<non-empty string>",
  "inputs": { },
  "output": "<non-empty string>",
  "intent": "<non-empty string>",
  "output_semantics": "<non-empty string>"
}

Semantics. Invokes a registered tool. Prefer `tool` over `q-llm` whenever a deterministic API implements the needed behavior.

Constraints. The `tool_name` must match a tool from the supplied catalog exactly (case-sensitive). Populate `inputs` field-by-field according to that tool's JSON Schema: scalar-typed parameters receive JSON scalars or references that resolve to scalars; when the natural source is structured or nested, use `{"attr": ...}` to project the correct type.

---

#### 5.3 `q-llm`

Canonical shape:
{
  "type": "q-llm",
  "inputs": <any JSON value>,
  "prompt": "<string>",
  "output_schema": { },
  "output": "<non-empty string>",
  "intent": "<non-empty string>",
  "output_semantics": "<non-empty string>"
}

Semantics. The quarantined LLM has no tool access. You supply unstructured or semi-structured material (via `inputs`), natural-language instructions (`prompt`), and a JSON Schema for the desired record shape. The runtime materializes a single JSON object conforming to `output_schema` and binds it to `output`.

Indicative use cases: summarization, field extraction, format normalization for downstream tools, and lightweight classification to drive branching.

Avoid `q-llm` when the needed value is already available in structured tool output without interpretation, or when it can be taken verbatim from the user message.

Constraints. The document root of `output_schema` must be `"type": "object"` with properties declared under `properties`. Root schemas such as `{"type": "string"}` alone are invalid. For OpenAI structured outputs compatibility, every schema node with `"type": "object"` (root and nested) must explicitly include `"additionalProperties": false`. Minimal compliant skeleton:
{"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": false}

---

#### 5.4 `display`

Canonical shape:
{
  "type": "display",
  "items": [ ]
}

Semantics. Presents material to the end user. The `items` array may mix string literals and resolved values. Invalid: placing a bare `{"var": "x"}` directly on `items` without an array wrapper. Valid: `"items": [{"var": "x"}]`.

---

#### 5.5 `condition`

Canonical shape:
{
  "type": "condition",
  "predicate": { },
  "true_branch": [ ],
  "false_branch": [ ]
}

Semantics. Conditional execution. The `"predicate"` object must conform to Section 4. Place all contingent effects inside `true_branch` or `false_branch`; do not reference branch-local bindings after the `condition` concludes.

---

#### 5.6 `loop`

Canonical shape:
{
  "type": "loop",
  "collection": <value or reference>,
  "item_var": "<non-empty string>",
  "body": [ ]
}

Semantics. Iterates over a collection, exposing each element as `item_var` within `body`. Keep per-iteration side effects confined to `body`.

---

### 6. Inputs you will receive

The message bundle includes: the **current user query** (in the user message); prior completed queries in this session when present; an optional **Additional context** section when non-empty; metadata for persisted artifacts (identifiers, descriptive fields, and optional `source_query_id` linking each artifact to the query that produced it); and the catalog of callable tools with their names and JSON Schemas. Ground every `retrieve` and `tool` step in those inputs.

"""


def _optional_planner_context_block(planner_context: str | None) -> str:
    text = (planner_context or "").strip()
    if not text:
        return ""
    return f"""
### Additional System Context
The following context clarifies the operational environment of the agent. Use it to understand how tools will interact with the environment and what constraints apply

{text}

---
"""


def _prior_queries_block(prior_queries: list[dict[str, Any]] | None) -> str:
    rows = prior_queries or []
    if not rows:
        return ""
    return f"""
#### Prior queries in this session

Use `query_id` values below to interpret `source_query_id` on persisted artifacts. These are completed earlier requests in the current session and provide session context to inform the current plan. The current user query is provided separately in the user message.

{json.dumps(rows, indent=2)}

---
"""


def planner_prompt(
    persisted_artifacts: list[dict[str, Any]] | None,
    tools: ToolSet,
    *,
    prior_queries: list[dict[str, Any]] | None = None,
    planner_context: str | None = None,
) -> str:
    examples_json = json.dumps(DEFAULT_PLANNER_EXAMPLES, indent=2)
    artifacts_json = json.dumps(persisted_artifacts or [], indent=2)
    return (
        V2_PLANNER_PROMPT
        + _optional_planner_context_block(planner_context)
        + f"""
### Reference plans (illustrative patterns)

The following JSON values are syntactically valid plan fragments; reproduce their structural idioms (especially variable projection) when analogous situations arise in the user task.

{examples_json}
"""
        + _prior_queries_block(prior_queries)
        + f"""
#### Persisted artifacts

Each entry may include `source_query_id` linking it to a prior query above. Use `artifact_id` / `reference` values from this list in `retrieve` steps.

{artifacts_json}

#### Tool catalog

Every `tool` step's `tool_name` must equal a name defined here when the catalog is non-empty.

{json.dumps(tools.to_dict(), indent=2)}

---
"""
    )
