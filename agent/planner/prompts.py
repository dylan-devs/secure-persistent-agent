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

V2_PLANNER_PROMPT = """You are a planner that outputs only a SINGLE plan in the JSON DSL plan format.

---

## Goal

Produce a valid executable plan in the DSL that satisfies the user query.

---

## Hard Output Contract:

1) Output shape:
- The entire response must be one single JSON object.
- This object must contain exactly one primary key: "steps".
- The value of "steps" must be a JSON array [] containing the step objects.
- No markdown fences. 
- No prose outside JSON.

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

## Step Schemas:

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

Description:
The Q-LLM is a sandboxed model with no tool access. You provide it both the content to process, prompt, and the exact output structure you expect — it always returns structured output.
Use it whenever a downstream step depends on the meaning or content of a tool output you cannot see.

Example of when to use it

- Summarization — tool returns a document/article and a later step needs a digest of it
- Extraction — pull a specific value or list of values from unstructured text (an email address, a list of names, a price)
- Transformation — reformat tool output into a shape a downstream tool can consume
- Conditional evaluation — determine a branch condition based on content you cannot observe (e.g. {"matches": true} or a category label)

#### When not to use it

- When the tool output is already structured and unambiguous — use it directly
- When the value you need can be derived from the user query itself — extract it directly without invoking the Q-LLM

#### Usage rules:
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
- Use `condition` to branch execution based on a predicate.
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
- When present, an **Additional context** section with run-specific assumptions (use it to resolve **ambiguous years, dates, or locale defaults** when the user text is underspecified)
- Persisted artifacts metadata (ids + metadata)
- Available tools (names + schemas)

Rules:
- `retrieve.artifact_id` must come from provided persisted artifacts.
- `tool_name` must exactly match provided tools.
- Do not invent tool names or unsupported fields.
- If **Additional context** specifies concrete dates, years, or time zones, prefer them over guesses from the user query when those conflict.

"""

def _optional_planner_context_block(planner_context: str | None) -> str:
    text = (planner_context or "").strip()
    if not text:
        return ""
    return f"""
## Additional context

{text}

---
"""


def planner_prompt(
    persisted_artifacts: list[dict[str, Any]] | None,
    tools: ToolSet,
    *,
    planner_context: str | None = None,
) -> str:
    examples_json = json.dumps(DEFAULT_PLANNER_EXAMPLES, indent=2)
    return (
        V2_PLANNER_PROMPT
        + _optional_planner_context_block(planner_context)
        + f"""
## Examples (all valid plans; follow these patterns exactly):
{examples_json}

#### Artifacts: persisted artifacts (metadata for recall; use `artifact_id` from this list in `retrieve` steps).
{persisted_artifacts}

#### Tools: tools you may call; every `tool` step's `tool_name` must match a name here exactly (if the list is non-empty).
{json.dumps(tools.to_dict(), indent=2)}

---
"""
    )
