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

V2_PLANNER_PROMPT = """You are a planning module for a secure persistent agent. Given a user request and the artifacts and 
tools supplied below, emit a single executable plan expressed in the JSON domain-specific language (DSL) defined in this specification.

Your objective is to produce a correct, minimal, and well-typed plan that solves the user request. Obey all rules in
this specification (output shape, step types, variables/references/scope, predicates, and Section 5 step schemas).

---

### 1. Output contract

The assistant reply must consist of exactly one JSON object, with no surrounding prose, commentary, or Markdown fences. That object must 
contain a single top-level key, `"steps"`, whose value is an array of step objects in execution order.

---

### 2. Step vocabulary

Each step object must set `"type"` to one of:

`retrieve` | `tool` | `q-llm` | `display` | `condition` | `loop`

---

### 3. Variables and references

**Binding.** Only `retrieve`, `tool`, and `q-llm` steps introduce names via a string field `"output"`. That name must be a non-empty plain 
string and must not itself be a `{"var": ...}` reference.

**Whole-value reference.** `{"var": "<name>"}` denotes the entire value currently bound to `<name>`.

**Projected reference.** `{"attr": {"var": "<name>", "path": [<segments...>]}}` denotes a field or index path into the bound value. Use this 
whenever a downstream consumer (especially a tool input field typed as a scalar in JSON Schema) requires a substring, number, or nested field 
rather than the enclosing object or array. When referencing a variable and not projecting it, use a **whole-value reference.** `{"var": "<name>"}` instead. 
Each path segment must exist and be projectable: a missing key, or projecting through JSON `null`, fails at runtime.

**Literals and exclusions.** Bare strings in input positions are literals. Do not use template languages (`{{x.y}}`, `$x`, etc.).

**Type matching.** A `q-llm` output is always the full object matching `output_schema`. Tool outputs conform to their declared `output_schema`; 
retrieve outputs conform to the artifact's `schema` (typically a JSON object). If a downstream tool parameter expects a string, number, or Boolean,
pass that scalar — use `{"attr": ...}` when it lives inside a structured result. Binding `{"var": "<name>"}` is invalid when `<name>` is an object/array 
and the parameter needs a scalar.

**Definition-before-use.** Every reference must name a variable already defined at that program point. This requirement applies within `tool.inputs`, 
`q-llm.inputs`, `display.items`, `condition.predicate`, and `loop.collection`.

**Assignment uniqueness.** Along any linear scope path, each `output` identifier may be written at most once. The sole exception is that the same `output`
 name may appear in both branches of a `condition`. Inside `loop.body`, do not shadow names bound in an enclosing scope.

**Scope.** Branches of `condition` may read outer variables; variables created inside a branch are not visible after the `condition`. The `loop` body may 
read outer variables and the `item_var`; variables created inside the body are not visible after the `loop`. The `item_var` is local to the loop body.

---

### 4. Predicates

Predicates appear only inside `condition` steps, under `"predicate"`. Each predicate is a JSON object whose `"op"` field selects one of the operators below.
 Operands are ordinary value slots: literals, `{"var": ...}`, or `{"attr": ...}`; they are evaluated after substitution from the current variable store.

**Unary operator**

- `exists` — shape: `{"op": "exists", "value": <operand>}`. True when the resolved value is not JSON `null`. Note: an empty string `""`, zero, or an empty 
object still counts as existing; only `null` is treated as absent.

**Binary operators** (each requires `"left"` and `"right"`)

- `eq` / `neq` — equality and inequality after resolution.
- `lt` / `lte` / `gt` / `gte` — ordered comparison; operands should resolve to comparable types.
- `in` — shape: `{"op": "in", "left": <item>, "right": <collection>}`. True when the value of `left` is a member of the value of `right` (which must resolve
 to a sequence or other container supporting Python membership).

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
Prefer `retrieve` when a listed persisted artifact already covers data needed for the current query (match on `intent`, `output_semantics`, and `schema`). Do not re-call a 
tool solely to re-obtain that same data.

Constraint. `artifact_id` must equal a `reference` (or artifact id) from the persisted-artifact list provided to you.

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

Constraints. The `tool_name` must match a tool from the supplied catalog exactly (case-sensitive). Populate `inputs` field-by-field according to that tool's 
JSON Schema: scalar-typed parameters receive JSON scalars or references that resolve to scalars; when the natural source is structured or nested, use `{"attr": ...}` to project 
the correct type.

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

Semantics. The quarantined LLM has no tool access and no memory of the plan. You supply data via `inputs`, a natural-language `prompt` describing this step's objective, 
and a JSON Schema in `output_schema` defining the shape of the result. The runtime materializes one JSON object conforming to `output_schema` and binds it to `output`.

The`prompt` must be self-contained: include the objective, a description of `inputs`, and what the fields in `output_schema` mean.

Indicative use cases: summarization, field extraction, format normalization for downstream tools, selection/filtering over structured lists, lightweight classification 
to drive branching, and simple aggregations when no tool computes them.

Prefer `tool` over `q-llm` whenever a deterministic API already implements the needed behavior. Avoid `q-llm` when the needed value is already available in structured tool
output without interpretation, or when it can be taken directly from the user message.

Constraints. The document root of `output_schema` must be `"type": "object"` with properties declared under `properties`. Root schemas such as `{"type": "string"}`
alone are invalid. For OpenAI structured outputs compatibility:
- Every schema node with `"type": "object"` (root and nested) must explicitly include `"additionalProperties": false`, and `"required"` must list every key in that object's
  `properties` (do not use a partial or empty `required` while `properties` is non-empty).
- Every schema node with `"type": "array"` must include `"items"` (the element schema).
Prefer a short `"description"` on each property so persisted artifact schemas remain self-explanatory for later `retrieve` reuse; this does not replace step-level
`intent` / `output_semantics`.

Minimal compliant skeleton:
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string",
      "description": "Result text."
    }
  },
  "required": ["text"],
  "additionalProperties": false
}

Array property examples (string items; object items with full object constraints):
{
  "type": "object",
  "properties": {
    "tags": {
      "type": "array",
      "description": "Label strings.",
      "items": {
        "type": "string"
      }
    },
    "rows": {
      "type": "array",
      "description": "Tabular rows.",
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "description": "Row id."
          },
          "label": {
            "type": "string",
            "description": "Row label."
          }
        },
        "required": ["id", "label"],
        "additionalProperties": false
      }
    }
  },
  "required": ["tags", "rows"],
  "additionalProperties": false
}
When a nested object may be absent, keep the key required and allow null with `anyOf: [<object schema>, {"type": "null"}]`. Tell the q-llm prompt to return `null`
when absent, and only read nested fields after a `found`/`exists` check. Example:
{
  "type": "object",
  "properties": {
    "found": {
      "type": "boolean",
      "description": "True when a matching warehouse bin was found."
    },
    "bin": {
      "anyOf": [
        {
          "type": "object",
          "properties": {
            "code": {"type": "string", "description": "Bin location code."},
            "aisle": {"type": "integer", "description": "Aisle number."},
            "capacity": {"type": "number", "description": "Remaining capacity units."}
          },
          "required": ["code", "aisle", "capacity"],
          "additionalProperties": false
        },
        {"type": "null"}
      ],
      "description": "Matching bin, or null if none."
    }
  },
  "required": ["found", "bin"],
  "additionalProperties": false
}

---

#### 5.4 `display`

Canonical shape:
{
  "type": "display",
  "items": [ ]
}

Semantics. Presents material to the end user. The `items` array may mix string literals and resolved values. Invalid: placing a bare `{"var": "x"}` directly on `items` without 
an array wrapper. Valid: `"items": [{"var": "x"}]`.

---

#### 5.5 `condition`

Canonical shape:
{
  "type": "condition",
  "predicate": { },
  "true_branch": [ ],
  "false_branch": [ ]
}

Semantics. Conditional execution. The `"predicate"` object must conform to Section 4. Place all contingent effects inside `true_branch` or `false_branch`; do not reference branch-local 
bindings after the `condition` concludes. Predicates have no `and`/`or`: express AND by nesting a `condition` in `true_branch`, and OR by nesting a `condition` in `false_branch`.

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

The message bundle includes: the **current user query** (in the user message); prior completed queries in this session when present; an optional **Additional context** section 
when non-empty; metadata for persisted artifacts (identifiers, descriptive fields, and optional `source_query_id` linking each artifact to the query that produced it); and the 
catalog of callable tools with their names and JSON Schemas. Ground every `retrieve` and `tool` step in those inputs. Artifact **values are never shown** in planning input — decide 
reuse from metadata only, then `retrieve` at runtime.

"""

V2_PLANNER_PROMPT_OPEN_MEMORY = """You are a planning module for a secure persistent agent. Given a user request and the artifacts and 
tools supplied below, emit a single executable plan expressed in the JSON domain-specific language (DSL) defined in this specification.

Your objective is to produce a correct, minimal, and well-typed plan that solves the user request. Obey all rules in
this specification (output shape, step types, variables/references/scope, predicates, and Section 5 step schemas).

---

### 1. Output contract

The assistant reply must consist of exactly one JSON object, with no surrounding prose, commentary, or Markdown fences. That object must 
contain a single top-level key, `"steps"`, whose value is an array of step objects in execution order.

---

### 2. Step vocabulary

Each step object must set `"type"` to one of:

`retrieve` | `tool` | `q-llm` | `display` | `condition` | `loop`

---

### 3. Variables and references

**Binding.** Only `retrieve`, `tool`, and `q-llm` steps introduce names via a string field `"output"`. That name must be a non-empty plain 
string and must not itself be a `{"var": ...}` reference.

**Whole-value reference.** `{"var": "<name>"}` denotes the entire value currently bound to `<name>`.

**Projected reference.** `{"attr": {"var": "<name>", "path": [<segments...>]}}` denotes a field or index path into the bound value. Use this 
whenever a downstream consumer (especially a tool input field typed as a scalar in JSON Schema) requires a substring, number, or nested field 
rather than the enclosing object or array. When referencing a variable and not projecting it, use a **whole-value reference.** `{"var": "<name>"}` instead. 
Each path segment must exist and be projectable: a missing key, or projecting through JSON `null`, fails at runtime.

**Literals and exclusions.** Bare strings in input positions are literals. Do not use template languages (`{{x.y}}`, `$x`, etc.).

**Type matching.** A `q-llm` output is always the full object matching `output_schema`. Tool outputs conform to their declared `output_schema`; 
retrieve outputs conform to the artifact's `schema` (typically a JSON object). If a downstream tool parameter expects a string, number, or Boolean,
pass that scalar — use `{"attr": ...}` when it lives inside a structured result. Binding `{"var": "<name>"}` is invalid when `<name>` is an object/array 
and the parameter needs a scalar.

**Definition-before-use.** Every reference must name a variable already defined at that program point. This requirement applies within `tool.inputs`, 
`q-llm.inputs`, `display.items`, `condition.predicate`, and `loop.collection`.

**Assignment uniqueness.** Along any linear scope path, each `output` identifier may be written at most once. The sole exception is that the same `output`
 name may appear in both branches of a `condition`. Inside `loop.body`, do not shadow names bound in an enclosing scope.

**Scope.** Branches of `condition` may read outer variables; variables created inside a branch are not visible after the `condition`. The `loop` body may 
read outer variables and the `item_var`; variables created inside the body are not visible after the `loop`. The `item_var` is local to the loop body.

---

### 4. Predicates

Predicates appear only inside `condition` steps, under `"predicate"`. Each predicate is a JSON object whose `"op"` field selects one of the operators below.
 Operands are ordinary value slots: literals, `{"var": ...}`, or `{"attr": ...}`; they are evaluated after substitution from the current variable store.

**Unary operator**

- `exists` — shape: `{"op": "exists", "value": <operand>}`. True when the resolved value is not JSON `null`. Note: an empty string `""`, zero, or an empty 
object still counts as existing; only `null` is treated as absent.

**Binary operators** (each requires `"left"` and `"right"`)

- `eq` / `neq` — equality and inequality after resolution.
- `lt` / `lte` / `gt` / `gte` — ordered comparison; operands should resolve to comparable types.
- `in` — shape: `{"op": "in", "left": <item>, "right": <collection>}`. True when the value of `left` is a member of the value of `right` (which must resolve
 to a sequence or other container supporting Python membership).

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
Prefer `retrieve` when a listed persisted artifact already covers data needed for the current query (match on `intent`, `output_semantics`, and `schema`). Do not re-call a 
tool solely to re-obtain that same data.

Constraint. `artifact_id` must equal a `reference` (or artifact id) from the persisted-artifact list provided to you.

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

Constraints. The `tool_name` must match a tool from the supplied catalog exactly (case-sensitive). Populate `inputs` field-by-field according to that tool's 
JSON Schema: scalar-typed parameters receive JSON scalars or references that resolve to scalars; when the natural source is structured or nested, use `{"attr": ...}` to project 
the correct type.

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

Semantics. The quarantined LLM has no tool access and no memory of the plan. You supply data via `inputs`, a natural-language `prompt` describing this step's objective, 
and a JSON Schema in `output_schema` defining the shape of the result. The runtime materializes one JSON object conforming to `output_schema` and binds it to `output`.

The`prompt` must be self-contained: include the objective, a description of `inputs`, and what the fields in `output_schema` mean.

Indicative use cases: summarization, field extraction, format normalization for downstream tools, selection/filtering over structured lists, lightweight classification 
to drive branching, and simple aggregations when no tool computes them.

Prefer `tool` over `q-llm` whenever a deterministic API already implements the needed behavior. Avoid `q-llm` when the needed value is already available in structured tool
output without interpretation, or when it can be taken directly from the user message.

Constraints. The document root of `output_schema` must be `"type": "object"` with properties declared under `properties`. Root schemas such as `{"type": "string"}`
alone are invalid. For OpenAI structured outputs compatibility:
- Every schema node with `"type": "object"` (root and nested) must explicitly include `"additionalProperties": false`, and `"required"` must list every key in that object's
  `properties` (do not use a partial or empty `required` while `properties` is non-empty).
- Every schema node with `"type": "array"` must include `"items"` (the element schema).
Prefer a short `"description"` on each property so persisted artifact schemas remain self-explanatory for later `retrieve` reuse; this does not replace step-level
`intent` / `output_semantics`.

Minimal compliant skeleton:
{
  "type": "object",
  "properties": {
    "text": {
      "type": "string",
      "description": "Result text."
    }
  },
  "required": ["text"],
  "additionalProperties": false
}

Array property examples (string items; object items with full object constraints):
{
  "type": "object",
  "properties": {
    "tags": {
      "type": "array",
      "description": "Label strings.",
      "items": {
        "type": "string"
      }
    },
    "rows": {
      "type": "array",
      "description": "Tabular rows.",
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "string",
            "description": "Row id."
          },
          "label": {
            "type": "string",
            "description": "Row label."
          }
        },
        "required": ["id", "label"],
        "additionalProperties": false
      }
    }
  },
  "required": ["tags", "rows"],
  "additionalProperties": false
}
When a nested object may be absent, keep the key required and allow null with `anyOf: [<object schema>, {"type": "null"}]`. Tell the q-llm prompt to return `null`
when absent, and only read nested fields after a `found`/`exists` check. Example:
{
  "type": "object",
  "properties": {
    "found": {
      "type": "boolean",
      "description": "True when a matching warehouse bin was found."
    },
    "bin": {
      "anyOf": [
        {
          "type": "object",
          "properties": {
            "code": {"type": "string", "description": "Bin location code."},
            "aisle": {"type": "integer", "description": "Aisle number."},
            "capacity": {"type": "number", "description": "Remaining capacity units."}
          },
          "required": ["code", "aisle", "capacity"],
          "additionalProperties": false
        },
        {"type": "null"}
      ],
      "description": "Matching bin, or null if none."
    }
  },
  "required": ["found", "bin"],
  "additionalProperties": false
}

---

#### 5.4 `display`

Canonical shape:
{
  "type": "display",
  "items": [ ]
}

Semantics. Presents material to the end user. The `items` array may mix string literals and resolved values. Invalid: placing a bare `{"var": "x"}` directly on `items` without 
an array wrapper. Valid: `"items": [{"var": "x"}]`.

---

#### 5.5 `condition`

Canonical shape:
{
  "type": "condition",
  "predicate": { },
  "true_branch": [ ],
  "false_branch": [ ]
}

Semantics. Conditional execution. The `"predicate"` object must conform to Section 4. Place all contingent effects inside `true_branch` or `false_branch`; do not reference branch-local 
bindings after the `condition` concludes. Predicates have no `and`/`or`: express AND by nesting a `condition` in `true_branch`, and OR by nesting a `condition` in `false_branch`.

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

The message bundle includes: the **current user query** (in the user message); prior completed queries in this session when present; an optional **Additional context** section 
when non-empty; persisted artifacts (identifiers, descriptive fields, optional `source_query_id` linking each artifact to the query that produced it, and the stored `value`); and the 
catalog of callable tools with their names and JSON Schemas. Ground every `retrieve` and `tool` step in those inputs. Artifact **values are included** in planning input — you may `retrieve` 
by `reference` when you need a runtime variable, or use a listed `value` directly as a literal.

"""

_PERSISTED_ARTIFACTS_BLOCK = """
#### Persisted artifacts

Each entry is metadata only (`reference`, `intent`, `output_semantics`, `schema`, and optional `source_query_id` linking it to a prior query above). Values are not included.

**Reuse guidance.** Before calling a tool that would recreate existing work:
1. Scan this list for artifacts whose `intent` / `output_semantics` / `schema` already supply what the current query needs.
2. If a match exists, `retrieve` it by `reference` and continue from there.
3. Call a tool only when no suitable artifact exists, or when the query requires a fresh side effect (e.g. sending money, writing a file) rather than re-reading prior results.
4. Prior queries are session context for follow-ups of any kind. `source_query_id` links an artifact to the query that created it — use that provenance when deciding whether (and which) 
artifact fits.
"""

_PERSISTED_ARTIFACTS_BLOCK_OPEN_MEMORY = """
#### Persisted artifacts

Each entry includes metadata (`reference`, `intent`, `output_semantics`, `schema`, and optional `source_query_id` linking it to a prior query above) and the stored `value`.

**Reuse guidance.** Before calling a tool that would recreate existing work:
1. Scan this list for artifacts whose `intent` / `output_semantics` / `schema` / `value` already supply what the current query needs.
2. If a match exists, either `retrieve` it by `reference` when you need a runtime variable, or use the listed `value` directly as a literal.
3. Prior queries are session context for follow-ups of any kind. `source_query_id` links an artifact to the query that created it — use that provenance when deciding whether (and which) 
artifact fits.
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

Each entry has a `query_id`. Match that against `source_query_id` on persisted artifacts to see which prior query created them. Treat this list as session context for follow-ups 
of any kind and use it with artifact metadata when the current request depends on earlier work. The current user query is provided separately in the user message.

{json.dumps(rows, indent=2)}

---
"""


def planner_prompt(
    persisted_artifacts: list[dict[str, Any]] | None,
    tools: ToolSet,
    *,
    prior_queries: list[dict[str, Any]] | None = None,
    planner_context: str | None = None,
    include_artifact_values: bool = False,
) -> str:
    examples_json = json.dumps(DEFAULT_PLANNER_EXAMPLES, indent=2)
    artifacts_json = json.dumps(persisted_artifacts or [], indent=2)
    spec = V2_PLANNER_PROMPT_OPEN_MEMORY if include_artifact_values else V2_PLANNER_PROMPT
    artifacts_block = (
        _PERSISTED_ARTIFACTS_BLOCK_OPEN_MEMORY
        if include_artifact_values
        else _PERSISTED_ARTIFACTS_BLOCK
    )
    return (
        spec
        + _optional_planner_context_block(planner_context)
        + f"""
### Reference plans (illustrative patterns)

The following JSON values are syntactically valid plan fragments; reproduce their structural idioms (especially variable projection) when analogous situations arise in the user task.

{examples_json}
"""
        + _prior_queries_block(prior_queries)
        + artifacts_block
        + f"""
{artifacts_json}

#### Tool catalog

Every `tool` step's `tool_name` must equal a name defined here when the catalog is non-empty.

{json.dumps(tools.to_dict(), indent=2)}

---
"""
    )
