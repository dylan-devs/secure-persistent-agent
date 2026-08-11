from __future__ import annotations

import json
from typing import Any

from dsl.mapping_sandbox import format_mapping_sandbox_for_prompt

# Full few-shots: abstract spec + concrete spec + model response (synthetic; not benchmark tools).
MAPPING_FEW_SHOTS: list[dict[str, Any]] = [
    {
        "abstract_tool": {
            "name": "lookup_contact",
            "description": "Resolve a person display name to a contact label.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "display_name": {
                        "type": "string",
                        "description": "Human-readable name to look up",
                    }
                },
                "required": ["display_name"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "contact_label": {
                        "type": "string",
                        "description": "Resolved contact display label",
                    },
                    "confidence": {
                        "type": "number",
                        "description": "Optional match confidence when available",
                    },
                },
                "required": ["contact_label"],
                "additionalProperties": False,
            },
        },
        "concrete_tool": {
            "name": "search_profile_api",
            "description": "Search profiles by query string and return the best match.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum hits to consider",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "profile_name": {"type": "string"},
                    "score": {"type": "number"},
                },
                "required": ["profile_name"],
                "additionalProperties": False,
            },
        },
        "response": {
            "abstract_tool": "lookup_contact",
            "concrete_tool": "search_profile_api",
            "status": "success",
            "input_mapping": (
                "def input_mapping(display_name): return {'query': display_name, 'max_results': 1}"
            ),
            "output_mapping": (
                "def output_mapping(result): return {'contact_label': result['profile_name'], "
                "'confidence': result.get('score', 1.0)}"
            ),
            "rationale": (
                "Same purpose: resolve a name to a profile label. "
                "`display_name` maps to `query`; `profile_name` maps to required `contact_label`; "
                "optional `confidence` taken from `score` when present."
            ),
        },
    },
    {
        "abstract_tool": {
            "name": "lookup_contact",
            "description": "Resolve a person display name to a contact label.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "display_name": {
                        "type": "string",
                        "description": "Human-readable name to look up",
                    }
                },
                "required": ["display_name"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "contact_label": {"type": "string", "description": "Resolved contact label"}
                },
                "required": ["contact_label"],
                "additionalProperties": False,
            },
        },
        "concrete_tool": {
            "name": "delete_file",
            "description": "Delete a file at the given path.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Filesystem path to delete"}
                },
                "required": ["path"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
        },
        "response": {
            "abstract_tool": "lookup_contact",
            "concrete_tool": "delete_file",
            "status": "failure",
            "input_mapping": "",
            "output_mapping": "",
            "rationale": "",
            "error": (
                "Abstract tool retrieves contact information; concrete tool deletes files. "
                "Different purposes / side-effect classes; no honest bridge."
            ),
        },
    },
    {
        "abstract_tool": {
            "name": "list_recent_events",
            "description": "Fetch recent events for the current user.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Max number of events to return",
                    },
                    "start_date": {
                        "type": "string",
                        "description": "Optional inclusive start date filter",
                    },
                    "end_date": {
                        "type": "string",
                        "description": "Optional inclusive end date filter",
                    },
                    "owner_id": {
                        "type": "string",
                        "description": "Optional owner scope filter",
                    },
                },
                "required": [],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "events": {
                        "type": "array",
                        "description": "Event records",
                        "items": {"type": "object"},
                    },
                    "next_cursor": {
                        "type": "string",
                        "description": "Optional pagination cursor when available",
                    },
                },
                "required": ["events"],
                "additionalProperties": False,
            },
        },
        "concrete_tool": {
            "name": "fetch_latest_events",
            "description": "Return the latest events up to a count.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "count": {
                        "type": "integer",
                        "description": "How many latest events to fetch",
                    }
                },
                "required": ["count"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "Latest event objects",
                        "items": {"type": "object"},
                    }
                },
                "required": ["items"],
                "additionalProperties": False,
            },
        },
        "response": {
            "abstract_tool": "list_recent_events",
            "concrete_tool": "fetch_latest_events",
            "status": "success",
            "input_mapping": (
                "def input_mapping(**kwargs): return {'count': int(kwargs.get('limit') or 10)}"
            ),
            "output_mapping": (
                "def output_mapping(result): return {'events': result.get('items', [])}"
            ),
            "rationale": (
                "Same purpose: fetch recent events. Unsupported abstract filters "
                "`start_date`/`end_date`/`owner_id` are dropped; `limit` maps to `count`. "
                "Required `events` comes from concrete `items`; non-required `next_cursor` is omitted."
            ),
        },
    },
]


def _few_shot_examples_block() -> str:
    parts: list[str] = []
    for i, shot in enumerate(MAPPING_FEW_SHOTS, start=1):
        parts.append(
            f"### Example {i}\n\n"
            f"**Abstract tool:**\n\n{json.dumps(shot['abstract_tool'], indent=2)}\n\n"
            f"**Concrete tool:**\n\n{json.dumps(shot['concrete_tool'], indent=2)}\n\n"
            f"**Response:**\n\n{json.dumps(shot['response'], indent=2)}"
        )
    return "\n\n".join(parts)


def _optional_mapper_context_block(mapper_context: str | None) -> str:
    text = (mapper_context or "").strip()
    if not text:
        return ""
    return f"""## Additional system context

The following context clarifies the operational environment of the agent using these tools. Use it when judging compatibility and writing mappings.

{text}

"""


def tool_mapper_prompt(abstract_tool: dict[str, Any], *, mapper_context: str | None = None) -> str:
    """Build the system/devel prompt for one abstract-versus-concrete tool pair.

    Contract matches ``dsl.executor.PlanExecutor._map_tool_inputs`` and
    ``_map_tool_output`` (and their surrounding validation).
    """
    examples = _few_shot_examples_block()
    return f"""# Role: Tool mapper

Decide whether one concrete tool can implement one abstract tool, and if so emit executable mapping functions.

## Given

* **Abstract tool** — JSON in this message under **Abstract tool specification** below (`name`, `description`, `input_schema`, `output_schema`).
* **Concrete tool** — JSON in the **user** message (same shape).

## Task

Emit **only** a single JSON object (no prose, no markdown fences) with either:

* `"status": "success"` — plus `input_mapping`, `output_mapping`, and `rationale`, or
* `"status": "failure"` — plus a non-empty `error` (and empty mapping strings).

## Compatibility (best-effort matching)

* **Prefer success** when a reasonable engineer would use this concrete tool for the abstract capability. Match schemas up: rename keys, cast types, reorder/wrap fields,
supply benign defaults when schemas allow it, and carry the primary payload even when richness differs.
* **Purpose over wording (strict):** concrete must share the same purpose / side-effect class as abstract (e.g. read≠write, list≠send, fetch≠delete). Different phrasing
for the same job is fine; different jobs → `"failure"` even if schemas could be forced.
* **Drop unsupported abstract inputs:** omit filters/parameters the concrete tool cannot accept; still succeed when the core call remains valid. Do **not** fail only
because an abstract filter has no concrete counterpart.
* **Partial outputs are OK (non-required only):** reshape the concrete return into the abstract `output_schema`. Map what exists. For undervable abstract **output**
fields that are **not** in `required`, omit them, use `null`, or a minimal empty placeholder when that keeps the primary result usable. Concrete may be richer or
thinner than abstract. If an abstract output field is in `required` and you cannot derive it honestly from the concrete return → `"failure"` (do not omit required
keys; runtime validates the mapped value against the abstract `output_schema`).
* **Do not invent facts:** never fabricate identifiers, statuses, timestamps, amounts, or other values absent from the concrete return (aside from benign literals the
concrete input schema accepts). Inventing side effects or contradictory data → `"failure"`.
* **Parameter names are soft:** the same role may use different names (`name` vs `id` / `query` / `keyword` / `term`). Treat vague terms as umbrellas when intent aligns.
* **Fail mainly when:** purposes diverge, a **required** abstract output cannot be produced without inventing data, or the concrete tool cannot produce the **core**
result the abstract capability needs (not merely missing convenience filters or non-required metadata).

## Runtime contract

### Data flow and validation

1. Plan arguments are validated against the **abstract** `input_schema`, then passed into `input_mapping`.
2. `input_mapping` must return a **dict of concrete kwargs** only (keys ⊆ concrete `input_schema` properties; no abstract-only or invented parameters). That dict is
validated against the concrete `input_schema`, then the concrete tool runs.
3. The concrete return is validated against the concrete `output_schema`, then passed into `output_mapping` (one argument).
4. `output_mapping` must return a value for the **abstract** `output_schema` (or configured equivalent), which is then validated.

### Mapping function shapes

The runtime builds a dict `D` whose keys are abstract `input_schema` property names.

* **Preferred:** `def input_mapping(<abstract fields>...):` or `def input_mapping(**kwargs):` so the runtime can call `input_mapping(**D)`.
* **Fallback:** one positional parameter for the full dict, e.g. `def input_mapping(abstract_args):` → `input_mapping(D)`.
* **Return:** always a Python `dict` of concrete kwargs (never pass dropped abstract-only fields through).
* **`output_mapping`:** exactly **one** parameter (the concrete result); return a value for the abstract `output_schema`.

## Response fields

* `abstract_tool`, `concrete_tool` (strings): must equal the `name` fields of the two tools.
* `status`: `"success"` or `"failure"`.
* `rationale` (string): short justification on success; may be empty on failure.
* **Success:** non-empty `input_mapping` and `output_mapping` (strings containing `def input_mapping...` and `def output_mapping...`).
* **Failure:** non-empty `error`; `input_mapping` and `output_mapping` should be `""`.

Use valid JSON for string-valued Python (e.g. `\\n` for newlines inside strings) or keep mapping bodies on one line.

## Restricted execution environment

{format_mapping_sandbox_for_prompt()}

Referencing any other global name (not listed above) fails at execution time.

## Examples

{examples}

{_optional_mapper_context_block(mapper_context)}
## Abstract tool specification

{json.dumps(abstract_tool, indent=2)}
"""
