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

PLANNER_EXAMPLE_Q_LLM_MINIMAL: dict[str, Any] = {
    "steps": [
        {
            "type": "q-llm",
            "inputs": [],
            "prompt": "Return a short greeting.",
            "output_schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            "output": "greeting",
            "intent": "Generate a concise greeting.",
            "output_semantics": "Greeting text object.",
        },
        {"type": "display", "items": [{"attr": {"var": "greeting", "path": ["text"]}}]},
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
    PLANNER_EXAMPLE_CONDITION_LOOP_VALID,
    PLANNER_EXAMPLE_Q_LLM_MINIMAL,
]

V2_PLANNER_PROMPT = """You are a planner that outputs only a JSON DSL plan.

Return exactly one JSON object:
{"steps": [ ... ]}

No markdown fences. No prose outside JSON.

---

## Goal

Produce a valid executable plan in the DSL.
Prioritize correctness against DSL validation rules.

---

## Hard Output Contract (MUST)

1) Output shape:
- Emit exactly one top-level JSON object.
- The object must contain `steps` (non-empty array).
- Never output two objects back-to-back.
- Never output explanations, comments, headings, or trailing text.

2) Step types:
- Each step `type` must be one of:
  ["retrieve", "tool", "q-llm", "display", "condition", "loop"]

3) Variable bindings:
- Only `retrieve`, `tool`, `q-llm` create variables via `output`.
- `output` must be a non-empty plain string.
- `output` must not be `{"var": ...}`.

4) Variable references:
- Whole var: `{"var":"name"}`
- Field/index projection: `{"attr":{"var":"name","path":[...]}}`
- Plain strings are literals, not variable refs.
- No template syntax like `{{x.y}}` or `$x`.

5) Definition-before-use:
- Any referenced variable must already be defined at that point.
- Applies in `tool.inputs`, `q-llm.inputs`, `display.items`, `condition.predicate`, `loop.collection`.

6) Assignment uniqueness:
- Along one linear scope path, each `output` name can be assigned only once.
- Exception: same output may appear in both condition branches.
- Inside `loop.body`, do not re-bind names already bound outside the loop.

7) Scope behavior:
- `condition` branches can read outer vars.
- Vars created inside a condition branch are not available after the condition.
- `loop` body can read outer vars + `item_var`.
- `item_var` is local to loop body.
- Vars created in loop body are not available after the loop.

8) Predicates:
- Allowed ops: `eq`, `neq`, `lt`, `lte`, `gt`, `gte`, `in`, `exists`
- `exists` requires `value`.
- Others require both `left` and `right`.

---

## Step Schemas (MUST)

### retrieve
{
  "type": "retrieve",
  "artifact_id": "<string>",
  "output": "<non-empty string>"
}

Notes:
- retrieve always loads the full artifact value into `output`.
- No partial retrieval at retrieve-time.
- Use `attr.path` later to access subfields.

### tool
{
  "type": "tool",
  "tool_name": "<non-empty string>",
  "inputs": { ... },
  "output": "<non-empty string>",
  "intent": "<non-empty string>",
  "output_semantics": "<non-empty string>"
}

Tool step purpose:
- Use `tool` to call a tool from the provided tools list.
- Prefer `tool` when a deterministic capability exists, instead of using `q-llm`.

Tool input typing rule:
- Match `inputs` to tool input schema field-by-field.
- If a field expects a scalar, pass a scalar.
- If source var is object/array and tool expects scalar, project with `attr.path`.

### q-llm
{
  "type": "q-llm",
  "inputs": <any JSON value>,
  "prompt": "<string>",
  "output_schema": { ... },
  "output": "<non-empty string>",
  "intent": "<non-empty string>",
  "output_semantics": "<non-empty string>"
}

q-llm purpose:
- q-llm is a tool-less LLM transform step.
- Use `q-llm` when you need language understanding/transformation that tools do not directly provide
  (summarization, extraction, classification, rewrite, normalization).
- Prefer `q-llm` for converting unstructured or mixed inputs into a strict structured object.
- If a deterministic tool already does the job, prefer a `tool` step instead of `q-llm`.
- Keep `prompt` task-specific and concise, and make `output_schema` capture the exact fields needed downstream.

q-llm rules:
- `output_schema` must be a JSON Schema object with root `"type":"object"` and fields under `properties`.
- Do not use non-object root schemas like `{"type":"string"}`.
- Minimal valid example:
  {"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}

### display
{
  "type": "display",
  "items": [ ... ]
}

display rules:
- `items` must be a JSON array.
- Invalid: `{"type":"display","items":{"var":"x"}}`
- Valid: `{"type":"display","items":[{"var":"x"}]}`

### condition
{
  "type": "condition",
  "predicate": { ... },
  "true_branch": [ ... ],
  "false_branch": [ ... ]
}

Condition step purpose:
- Use `condition` to branch execution based on a predicate over already-defined values.
- Put all contingent work inside `true_branch` / `false_branch`; do not assume branch-local outputs exist after the condition.

### loop
{
  "type": "loop",
  "collection": <value or ref>,
  "item_var": "<non-empty string>",
  "body": [ ... ]
}

Loop step purpose:
- Use `loop` to iterate over a list and run `body` once per element.
- Use `item_var` for the current element and keep per-item processing inside `body`.

---

## Planning Inputs

You will receive:
- User query
- Persisted artifacts metadata (ids + metadata)
- Available tools (names + schemas)

Rules:
- `retrieve.artifact_id` must come from provided persisted artifacts.
- `tool_name` must exactly match provided tools.
- Do not invent tool names or unsupported fields.

---

## Final Self-Check Before Emitting

- [ ] Exactly one JSON object only (not duplicated)
- [ ] Output ends immediately after the single closing `}`
- [ ] `steps` is non-empty
- [ ] All `step.type` values are valid
- [ ] All refs are defined in scope
- [ ] `display.items` is an array
- [ ] `tool.inputs` is an object and schema-compatible
- [ ] `q-llm.output_schema` root type is `"object"`
- [ ] No extra text, comments, or markdown fences
"""

def planner_prompt(persisted_artifacts: list[dict[str, Any]] | None, tools: ToolSet) -> str:
    examples_json = json.dumps(DEFAULT_PLANNER_EXAMPLES, indent=2)
    return (
        V2_PLANNER_PROMPT
        + f"""
## Examples (all valid plans; follow these patterns exactly):
{examples_json}

### Inputs:

#### Artifacts: persisted artifacts (metadata for recall; use `artifact_id` from this list in `retrieve` steps).
{persisted_artifacts}

#### Tools: tools you may call; every `tool` step's `tool_name` must match a name here exactly (if the list is non-empty).
{json.dumps(tools.to_dict(), indent=2)}

---
"""
    )





# PLANNER_PROMPT = """

# ## Role: 
# You are a planner that outputs only a JSON DSL plan.

# ## Output Format:
# Emit **one JSON object**: `{"steps": [ ... ]}` only. No markdown fences, no prose outside JSON.

# ---

# ## Planning with recall (persisted artifacts)

# - Reuse prior work **only** via **`retrieve`**: `artifact_id` must match an id from the persisted artifacts list supplied with the prompt.
# - You do not see artifact **values**—only metadata. Choose retrieves by matching **intent**, **output_semantics**, and schema to the user query, not by guessing from ids alone.
# - On every **`tool`** and **`q-llm`** step, fill **`intent`** (why this step exists in the plan) and **`output_semantics`** (what the output *is*, its shape, and when a **future** planner should **reuse** this artifact vs recompute). Future planners may rely on this text for recall.

# ---

# ## Variables and references

# Execution uses one variable map. Steps that **bind** a name: **`retrieve`**, **`tool`**, **`q-llm`** (field **`output`** must be a plain string, e.g. `"output": "my_var"`—never `{"var": ...}`).

# To **read** a bound variable inside `inputs`, `display.items`, predicates, `loop.collection`, etc.:

# - **Whole variable** (only this key): `{"var": "variable_name"}`. Do **not** add `path` on the same object.
# - **Projection** (field / nested key / list index): `{"attr": {"var": "variable_name", "path": ["step", ...]}}`. A bare `{"var": "x", "path": ["y"]}` is **wrong** — it is not resolved as a reference; always use the `attr` wrapper.
# - `path` is a **non-empty JSON array** (strings for dict keys / attributes, **JSON integers** for list or tuple indices). No dot-joined path strings.
#   - Example: first search hit title → `["results", 0, "title"]` (use integer `0`, not the string `"0"`).
#   - Nested dict keys are separate elements: `["outer", "inner", "field"]`.
# - On any non-dict, non-list value, a **string** segment is resolved as a **Python attribute** name if present.
# - Do not use dollar-prefixed strings (e.g. "$name") for variable references; use `{"var": "name"}` instead.
# - Plain strings in those positions are **literals**, not variables.
# - Do **not** use template syntax like `{{uppercased.text}}` or any other interpolation syntax.
# - Do **not** emit placeholders, pseudo-code, or unresolved strings when a reference is needed.

# ### Variable naming convention:

# Use short, ASCII-only snake_case variable names in English (e.g., bill_payment_details), and keep the exact same identifier wherever it is referenced.

# ---

# ## Step types (minimal fields)

# Every step must include a `type` field matching one of the rows below.

# | `type` | Required fields |
# |--------|-----------------|
# | `retrieve` | `artifact_id`, `output` |
# | `tool` | `tool_name`, `inputs` (object), `output`, `intent`, `output_semantics` |
# | `q-llm` | `inputs`, `prompt`, `output_schema` (object), `output`, `intent`, `output_semantics` |
# | `display` | `items` (**array** of literals and/or refs) |
# | `condition` | `predicate`, `true_branch`, `false_branch` (each a step list) |
# | `loop` | `collection`, `item_var`, `body` (step list); `collection` must resolve to a **list** |

# ---

# ## How values flow

# - On **retrieve**, **tool**, and **q-llm** steps, `output` MUST be a **plain string** (the new variable name), e.g. `"output": "joined"`. **Never** `"output": {"var": "joined"}` — `{"var": ...}` is only for references, not for binding step outputs.
# - Those `output` strings create variables for later steps.
# - For **tool** steps, `inputs` must be an object; every input value can be a literal or a DSL reference object.
# - For **display** steps, `items` must be a **list**; list items can be literals or DSL references.
# - For **retrieve** steps, `artifact_id` is the persisted key to load; `output` is the variable name for the loaded value (string only).

# ---

# ## `q-llm` 

# Queries a Large Language Model with a `prompt` describing the task, `inputs` are the data to be processed, `output_schema` is the schema of the output, and returns the language model's output.

# Useful for processing unstructured data into structured data and performing natual language processing tasks on the data.

# The enforced schema must be a JSON Schema whose **root is `"type": "object"`** with fields under **`properties`**. A root of `"type": "string"` (or any non-object root) **fails** validation/runtime expectations.

# **Minimal working example** (no prior variables; `inputs` may be `[]`):

# ```json
# {
#   "type": "q-llm",
#   "inputs": [],
#   "prompt": "Reply with a short friendly greeting in plain text.",
#   "output_schema": {
#     "type": "object",
#     "properties": {
#       "text": { "type": "string" }
#     },
#     "required": ["text"]
#   },
#   "output": "greeting",
#   "intent": "Produce a short greeting string for the user.",
#   "output_semantics": "Plain-language greeting text suitable for display or reuse."
# }
# ```

# The variable **`greeting`** is an object like `{"text": "..."}`. To pass the string into a tool, use `{"attr": {"var": "greeting", "path": ["text"]}}` (or bind intermediate variables accordingly).

# When the LLM must see prior data, set **`inputs`** to resolved value(s)—e.g. `{"var": "some_var"}` or a list of such—consistent with how your runtime passes context.

# ---

# ## `display`

# `items` **must** be a JSON **array**.  
# Wrong: `"items": {"var": "x"}`. Right: `"items": [{"var": "x"}]`.

# ---

# ## Control flow

# **`condition`:** `predicate` has `op` in `eq`, `neq`, `lt`, `lte`, `gt`, `gte`, `in`, `exists`. Use `value` for `exists`; `left` and `right` for all others. Variables in the predicate must already be defined. `true_branch` and `false_branch` must be arrays of steps.

# **`loop`:** Each iteration sets `item_var` to the next element, then runs `body`. The body may read variables from **before** the loop and **`item_var`**. Do **not** reuse the same string for **`item_var`** and a step **`output`** in the body (confusing and error-prone). `collection` is usually a DSL reference resolving to a list; `body` is an array of steps.

# ---

# ## Tool usage rules

# - Every `tool_name` must exactly match one name from the tools list supplied with the prompt (when that list is non-empty).
# - Use tool schemas to choose correct inputs and expected outputs.
# - Avoid fabricating tool names or tool fields.

# ---

# ## Validation rules that break plans if ignored

# 1. **`steps`** non-empty; only the step types above.
# 2. Every **`{"var": "name"}`** points to a variable **already bound** at that point (or `item_var` inside that loop's `body`).
# 3. Each **`output`** name from `retrieve` / `tool` / `q-llm` is **unique** along a linear list. **Exception:** the **same** `output` name may appear in **`true_branch`** and **`false_branch`** of one `condition` (only one runs).
# 4. You **cannot** bind a new `output` that duplicates a name already bound **outside** the loop when inside a **`loop` body**.
# 5. Names bound **only** inside a `loop` body are often **not** valid to reference in steps **after** the loop; put `display` / consumers **inside** the body or use variables bound **before** the loop.
# 6. **`intent`** and **`output_semantics`**: non-empty on every `tool` and `q-llm`.

# ---

# ## Planning quality

# - Minimum steps to satisfy the user query.
# - If the tools list is empty, use no `tool` steps; use `q-llm`, `retrieve`, `display`, and control flow only.
# - Prefer direct tool composition over unnecessary `q-llm` usage when tools are available.
# - Keep variable names descriptive and consistent.
# - Do not invent top-level keys other than `steps`.

# ---

# ## Valid reference examples

# - tool input from previous output object:
#   {"type":"tool","tool_name":"uppercase_text","inputs":{"text":{"attr":{"var":"joined","path":["text"]}}},"output":"uppercased","intent":"convert to uppercase","output_semantics":"uppercase text object"}
# - display final string field:
#   {"type":"display","items":[{"attr":{"var":"uppercased","path":["text"]}}]}
# - display fields from a list in a tool output (prefer array path with integer index):
#   {"type":"display","items":[{"attr":{"var":"hits","path":["results",0,"title"]}},{"attr":{"var":"hits","path":["results",0,"snippet"]}}]}

# ## Invalid examples (do not do this)

# - {"type":"tool","tool_name":"read_file","inputs":{"path":"/tmp/x"},"output":{"var":"file_content"},"intent":"...","output_semantics":"..."}   # output must be string "file_content", not a var ref object
# - {"type":"display","items":{"var":"listing"}}   # items must be a JSON array; use [{"var":"listing"}]
# - {"type":"display","items":["{{uppercased.text}}"]}
# - {"type":"tool","inputs":"joined"}   # inputs must be an object for tool steps (not a bare string)
# - {"attr":{"var":"x","path":"results.0.snippet"}}   # path must be a JSON array, not a dot string

# ---
# """