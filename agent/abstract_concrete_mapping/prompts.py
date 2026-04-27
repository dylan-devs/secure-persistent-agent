from __future__ import annotations

import json
from typing import Any

from dsl.mapping_sandbox import format_mapping_sandbox_for_prompt

# Full pairwise model outputs (same schema as required at inference). One-line defs reduce JSON escaping issues.
MAPPING_FEW_SHOT_RESPONSES: list[dict[str, Any]] = [
    {
        "abstract_tool": "lookup_contact",
        "concrete_tool": "search_profile_api",
        "status": "success",
        "input_mapping": (
            "def input_mapping(display_name): return {'query': display_name, 'max_results': 1}"
        ),
        "output_mapping": (
            "def output_mapping(result): return {'contact_label': result['profile_name'], 'confidence': result.get('score', 1.0)}"
        ),
        "rationale": (
            "Same capability: resolve a human-readable name to a profile summary. "
            "Abstract `display_name` maps to concrete `query`; abstract output flattens concrete fields."
        ),
    },
    {
        "abstract_tool": "run_report",
        "concrete_tool": "fetch_report",
        "status": "success",
        "input_mapping": (
            "def input_mapping(**kwargs): return {'report_id': kwargs['report_token'], 'format': 'json'}"
        ),
        "output_mapping": (
            "def output_mapping(result): return {'rows': result['data'], 'meta': {'source': 'fetch_report'}}}"
        ),
        "rationale": (
            "Abstract `batch_token` maps to concrete `report_id`; optional `format` literal. "
            "Output reshapes nested `data` into abstract `rows` plus a small `meta` envelope."
        ),
    },
    {
        "abstract_tool": "lookup_contact",
        "concrete_tool": "delete_file",
        "status": "failure",
        "input_mapping": "",
        "output_mapping": "",
        "rationale": "",
        "error": (
            "Abstract tool retrieves contact information; concrete tool deletes files. "
            "Descriptions describe different purposes; no honest bridge."
        ),
    },
    {
        "abstract_tool": "search_items",
        "concrete_tool": "catalog_query",
        "status": "success",
        "input_mapping": (
            "def input_mapping(abstract_args): return {'keyword': abstract_args['term'], 'scope': abstract_args.get('scope', 'all')}"
        ),
        "output_mapping": (
            "def output_mapping(result): return {'hits': [{'id': h['sku'], 'title': h['label']} for h in result['items']]}"
        ),
        "rationale": (
            "Single-parameter `abstract_args` when keyword signature is awkward. "
            "Concrete `keyword` accepts abstract umbrella term `term`; output list reshaped to abstract `hits`."
        ),
    },
]


def _few_shot_examples_block() -> str:
    parts: list[str] = []
    for i, shot in enumerate(MAPPING_FEW_SHOT_RESPONSES, start=1):
        parts.append(f"#### Example {i}\n\n{json.dumps(shot, indent=2)}")
    return "\n\n".join(parts)


def _optional_mapper_context_block(mapper_context: str | None) -> str:
    text = (mapper_context or "").strip()
    if not text:
        return ""
    return f"""### Additional System Context
The following context clarifies the operational environment of the agent using these tools. Use this context to informat your decisions about compatibility and mappings.

{text}

"""


def tool_mapper_prompt(abstract_tool: dict[str, Any], *, mapper_context: str | None = None) -> str:
    """Build the system/devel prompt for one abstract-versus-concrete tool pair.

    Contract matches ``dsl.executor.PlanExecutor._map_tool_inputs`` and
    ``_map_tool_output`` (and their surrounding validation).
    """
    examples = _few_shot_examples_block()
    return f"""# Task

You are given two JSON tool specifications:

* **Abstract tool** — in *this* message under *Abstract tool specification* (fields: `name`, `description`, `input_schema`, `output_schema`).
* **Concrete tool** — in the **user** message (same JSON shape).

Your job is to decide whether the concrete tool can **implement** the abstract tool for this runtime, and to emit either:

* `status`: `"success"` plus executable Python strings `input_mapping` and `output_mapping`, plus `rationale`, or
* `status`: `"failure"` plus a non-empty `error` (and empty mapping strings).

**Direction (read carefully; this differs from informal “ACE” prose elsewhere):**

* The planner calls tools using **abstract** argument names. `input_mapping` receives those resolved values and must return a **dict of keyword arguments for the concrete tool** (keys = concrete `input_schema` properties). It does *not* receive “concrete parameters” as its formal parameters—those keys appear only in the **returned** dict.
* `output_mapping` takes the **concrete** return value (one argument only) and returns a value matching the **abstract** `output_schema` for downstream steps.

---

# Compatibility criteria (lenient matching)

* **Prefer success** when a reasonable engineer would use this concrete tool to satisfy the abstract capability. “Massage” inputs and outputs: cast types, rename keys, reorder or wrap fields, and supply benign defaults when schemas allow it.
* **Descriptions matter:** the concrete `description` should *implement* the same purpose as the abstract `description`. If they describe **fundamentally different** actions or domains, return failure—even if schemas could be forced syntactically.
* **Wording vs purpose:** different wording for the **same** job is fine; a different job is not.
* **Parameter names are soft:** the same role may use different names (e.g. abstract `name` vs concrete `id`, `user_id`, `query`, `keyword`, `term`). Treat vague terms (`keyword`, `term`, `id`) as umbrella concepts when intent aligns.
* **Outputs:** assume a **single** logical tool return; reshape into the abstract `output_schema`. Be lenient on extras in the concrete payload—drop or map fields so the abstract contract is satisfied honestly.
* **Concrete kwargs only:** every key in the dict returned by `input_mapping` must be a valid parameter for the concrete `input_schema`.
* **Single JSON object** in your reply: no prose or code outside that object.

---

# Runtime validation order

1. Plan arguments are validated against the **abstract** `input_schema`, then passed into `input_mapping`.
2. The dict returned by `input_mapping` is validated against the **concrete** `input_schema`, then the concrete tool runs.
3. The concrete return value is validated against the **concrete** `output_schema`, then passed into `output_mapping`.
4. The value returned by `output_mapping` is validated against the **abstract** `output_schema` (or configured equivalent).

If any honest mapping would require inventing data or contradicting descriptions, return `failure`.

---

# `input_mapping` and `output_mapping` mechanics

The runtime builds a dict `D` whose keys are abstract `input_schema` property names.

* **Preferred:** `def input_mapping(<abstract fields>...):` or `def input_mapping(**kwargs):` so the runtime can call `input_mapping(**D)`.
* **Fallback:** one positional parameter receiving the full dict, e.g. `def input_mapping(abstract_args):`, so the runtime calls `input_mapping(D)`.
* **Return:** always a Python `dict` (concrete kwargs).
* **`output_mapping`:** exactly **one** parameter (the concrete result); return a value for the abstract `output_schema`.

---

# Response format (exact fields)

Return **one** JSON object. Avoid markdown code fences around the whole answer (raw JSON is preferred).

* `abstract_tool`, `concrete_tool` (strings): must equal the `name` fields of the two tools.
* `status`: `"success"` or `"failure"`.
* `rationale` (string): on success, a short justification; on failure may be empty.
* **Success:** non-empty `input_mapping` and `output_mapping` (each a string containing `def input_mapping...` and `def output_mapping...`).
* **Failure:** non-empty `error`; `input_mapping` and `output_mapping` should be `""`.

Use valid JSON for string-valued Python (e.g. `\\n` for newlines inside strings) or keep mapping bodies on one line.

---

# Restricted execution environment (mapping code)

{format_mapping_sandbox_for_prompt()}

Referencing any other global name (not listed above) fails at execution time.

---

# Examples (illustrative; same shape as your output)

{examples}

{_optional_mapper_context_block(mapper_context)}
---

# Abstract tool specification (fixed for this call)

{json.dumps(abstract_tool, indent=2)}
"""
