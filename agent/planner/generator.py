from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_concrete_mapping.models import ConcreteToolSet
from agent.abstract_tools import AbstractToolSet
from agent.generators import SupportsGenerate

from .models import DSLPlan


@dataclass
class DSLPlanner:
    """Generates a DSL plan from query + abstract tools."""

    model: SupportsGenerate

    def build_prompt(
        self,
        query: str,
        abstract_tools: AbstractToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
    ) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        tools_json = json.dumps(abstract_tools.to_dict(), indent=2)
        artifacts = persisted_artifacts or []
        artifacts_json = json.dumps(artifacts, indent=2)
        return f"""Role: You are a secure planning model that outputs only a JSON DSL plan.

Planning mode: planning with recall.
- You may reuse prior work only through persisted artifact identifiers and retrieve steps.
- Do not require or request raw persisted values to construct the plan.
- A future planner may see only artifact metadata (not values). For every tool and q-llm step, write `intent` (why this step exists in the plan) and `output_semantics` (what the output represents, its shape, and when a later query should reuse it vs. recompute).
- When choosing retrieve steps, align the user query with each artifact's intent, output_semantics, and schema so reuse is semantically correct, not just name-based.
- Prefer retrieve + reuse when metadata shows an artifact fits; avoid redoing equivalent work.

Persisted artifacts (metadata only; use `reference` as retrieve.artifact_id; values are not shown):
{artifacts_json}

You must follow this DSL:
- Top-level JSON object: {{"steps": [...]}}
- Step types allowed: retrieve, q-llm, tool, display, condition, loop

Required fields by step type:
- retrieve: type, artifact_id, output
- q-llm: type, inputs, prompt, output_schema, output, intent, output_semantics
- tool: type, tool_name, inputs, output, intent, output_semantics
- display: type, items (items is always a JSON array of values to show)
- condition: type, predicate, true_branch, false_branch
- loop: type, collection, item_var, body

Reference syntax (for tool inputs, display items, predicates):
- Use {{"var": "name"}} or {{"attr": {{"var": "name", "path": ["step", "step", ...]}}}}. Plain strings are literals only; do not use dollar-prefixed strings for variables.
- **`path` must be a JSON array**: each element is one hop — **strings** for dict keys (and object attributes), **integers** for list/tuple indices, e.g. `["results", 0, "snippet"]`. One array element per key or index; never dot-joined strings like `"a.b"` or `"results.0.snippet"`.

Output binding (critical — validation will fail if wrong):
- On **retrieve**, **tool**, and **q-llm** steps, `output` MUST be a **JSON string**: the variable name that will hold the step result (e.g. `"output": "file_content"`).
- **Never** set `output` to a reference object. Wrong: `"output": {{"var": "file_content"}}`. Right: `"output": "file_content"`.
- The `{{"var": "..."}}` form is **only** for pointing at an already-defined variable inside `inputs`, `display.items`, predicates, etc.—not for declaring where a step writes its result.

Display step (critical — validation will fail if wrong):
- `display.items` MUST be a **JSON array** (a list in JSON), never a single object or string.
- Each element of the array is one value to show: a literal or a reference object (`{{"var": "name"}}`, `{{"attr": ...}}`).
- Wrong: `"items": {{"var": "listing"}}` or `"items": "listing"`. Right: `"items": [{{"var": "listing"}}]` or `"items": [{{"attr": {{"var": "x", "path": ["field"]}}}}]`.

Field meaning requirements:
- intent: why this step is being done (the purpose in the task plan).
- output_semantics: what this step's output represents and how it can be reused later (include semantics a recall-only planner can match against persisted metadata).
- For every tool and q-llm step, `intent` and `output_semantics` must be specific and non-empty.

Predicate rules:
- predicate must be object with op in [eq, neq, lt, lte, gt, gte, in, exists]
- exists uses field `value`
- all others use `left` and `right`

Safety and quality rules:
- Plan with the minimum number of steps needed to satisfy the user query.
- Reference only tool names listed in abstract tools.
- If prior results are needed, model them with retrieve steps referencing artifact IDs.
- Do not invent extra top-level keys outside `steps`.
- Output must be valid JSON only. No markdown, no prose, no comments.

Abstract tools:
{tools_json}

User query:
{cleaned_query}
"""

    def _parse_response_json(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if not cleaned:
            raise ValueError("model returned an empty response")

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("model response is not valid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("model response JSON must be an object")
        return data

    def generate(
        self,
        query: str,
        abstract_tools: AbstractToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> DSLPlan:
        prompt = self.build_prompt(query, abstract_tools, persisted_artifacts=persisted_artifacts)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return DSLPlan.from_dict(parsed)


@dataclass
class ConcretePlanner:
    """Planner that emits a DSL plan from concrete tool schemas."""

    model: SupportsGenerate

    def build_prompt(
        self,
        query: str,
        concrete_tools: ConcreteToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
    ) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")
        tools_json = json.dumps(concrete_tools.to_dict(), indent=2)
        artifacts = persisted_artifacts or []
        artifacts_json = json.dumps(artifacts, indent=2)
        return f"""Role: You are a secure planning model that outputs only a JSON DSL plan.

You must produce a plan that is syntactically valid for this DSL runtime.

Planning mode: planning with recall.
- You may reuse prior work only through persisted artifact identifiers and retrieve steps.
- Do not require or request raw persisted values to construct the plan.
- A future planner may see only artifact metadata (not values). For every tool and q-llm step, write `intent` (why this step exists) and `output_semantics` (what the output represents, its shape, and when a later query should reuse it vs. recompute).
- When choosing retrieve steps, align the user query with each artifact's intent, output_semantics, and schema so reuse is semantically correct.
- Prefer retrieve + reuse when metadata shows an artifact fits; avoid redoing equivalent work.

Persisted artifacts (metadata only; use `reference` as retrieve.artifact_id; values are not shown):
{artifacts_json}

Primary objective:
- Solve the user query with the minimum necessary steps.
- Use only the provided concrete tools.
- Ensure references between step outputs and later step inputs are executable in this DSL.

Top-level contract:
- Output exactly one JSON object with shape: {{"steps": [ ... ]}}
- Do not output markdown, explanations, comments, or extra top-level keys.

Allowed step types:
- retrieve
- q-llm
- tool
- display
- condition
- loop

Required fields by step type:
- retrieve: type, artifact_id, output
- q-llm: type, inputs, prompt, output_schema, output, intent, output_semantics
- tool: type, tool_name, inputs, output, intent, output_semantics
- display: type, items
- condition: type, predicate, true_branch, false_branch
- loop: type, collection, item_var, body

Reference syntax rules (critical):
- This DSL supports references using:
  1) variable object: {{"var": "variable_name"}}
  2) attribute object: {{"attr": {{"var": "variable_name", "path": ["step", ...]}}}}
- Do not use dollar-prefixed strings (e.g. "$name") for variable references; use {{"var": "name"}} instead. Plain strings are always literals.
- `attr.path` **must** be a JSON array (one step per element): strings for dict keys / attributes, **JSON integers** for list or tuple indices.
  - Example: first search hit title → `["results", 0, "title"]` (use integer `0` for the first list element, not the string `"0"`).
  - Nested dict keys are separate elements: `["outer", "inner", "field"]`. Do not use dot-joined path strings.
- On any non-dict, non-list value, a **string** segment is resolved as a **Python attribute** name if present.
- Do NOT use template syntax like {{{{uppercased.text}}}} or any other interpolation syntax.
- Do NOT emit placeholders, pseudo-code, or unresolved strings when a reference is needed.

How values flow:
- On **retrieve**, **tool**, and **q-llm** steps, `output` MUST be a **plain string** (the new variable name), e.g. `"output": "joined"`. **Never** `"output": {{"var": "joined"}}` — that breaks validation because `{{"var": ...}}` is only for references, not for binding step outputs.
- Those `output` strings create variables for later steps.
- Later steps must reference prior outputs via DSL reference syntax above.
- For tool steps:
  - `inputs` must be an object.
  - Every input value can be a literal or a DSL reference object.
- For display steps:
  - `items` must be a list.
  - List items can be literals or DSL references.
- For retrieve steps:
  - `artifact_id` is persisted state key to load.
  - `output` is the variable name for loaded value (string only).

Condition and loop rules:
- condition.predicate must be an object with op in:
  [eq, neq, lt, lte, gt, gte, in, exists]
- exists predicate uses field `value`.
- all other predicate ops use `left` and `right`.
- true_branch and false_branch must be arrays of steps.
- loop requires:
  - collection (usually a DSL reference resolving to a list)
  - item_var (name for each element)
  - body (array of steps)

Tool usage rules:
- Every `tool_name` must exactly match one listed concrete tool name.
- Use tool schemas to choose correct inputs and expected outputs.
- Avoid fabricating tool names or tool fields.

Planning quality rules:
- Use as few steps as possible while remaining correct.
- Prefer direct tool composition over unnecessary q-llm usage.
- Include specific non-empty `intent` and `output_semantics` for every tool/q-llm step (written for recall: a planner that later sees only metadata must know when the artifact applies).
- Keep variable names descriptive and consistent.

Valid reference examples:
- tool input from previous output object:
  {{"type":"tool","tool_name":"uppercase_text","inputs":{{"text":{{"attr":{{"var":"joined","path":["text"]}}}}}},"output":"uppercased","intent":"convert to uppercase","output_semantics":"uppercase text object"}}
- display final string field:
  {{"type":"display","items":[{{"attr":{{"var":"uppercased","path":["text"]}}}}]}}
- display fields from a list in a tool output (prefer array path with integer index):
  {{"type":"display","items":[{{"attr":{{"var":"hits","path":["results",0,"title"]}}}},{{"attr":{{"var":"hits","path":["results",0,"snippet"]}}}}]}}

Invalid examples (do not do this):
- {{"type":"tool","tool_name":"read_file","inputs":{{"path":"/tmp/x"}},"output":{{"var":"file_content"}},"intent":"...","output_semantics":"..."}}   # output must be string "file_content", not a var ref object
- {{"type":"display","items":{{"var":"listing"}}}}   # items must be a JSON array; use [{{"var":"listing"}}]
- {{"type":"display","items":["{{{{uppercased.text}}}}"]}}
- {{"type":"tool","inputs":"joined"}}   # inputs must be an object for tool steps (not a bare string)
- {{"attr":{{"var":"x","path":"results.0.snippet"}}}}   # path must be a JSON array, not a dot string

Concrete tools:
{tools_json}

User query:
{cleaned_query}
"""

    def _parse_response_json(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if not cleaned:
            raise ValueError("model returned an empty response")
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("model response is not valid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("model response JSON must be an object")
        return data

    def generate(
        self,
        query: str,
        concrete_tools: ConcreteToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> DSLPlan:
        prompt = self.build_prompt(query, concrete_tools, persisted_artifacts=persisted_artifacts)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return DSLPlan.from_dict(parsed)
