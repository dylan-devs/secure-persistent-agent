from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import AbstractToolSet
from agent.models import SupportsGenerate

from .models import DSLPlan


@dataclass
class DSLPlanner:
    """Generates a DSL plan from query + abstract tools."""

    model: SupportsGenerate

    def build_prompt(self, query: str, abstract_tools: AbstractToolSet) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        tools_json = json.dumps(abstract_tools.to_dict(), indent=2)
        return f"""Role: You are a secure planning model that outputs only a JSON DSL plan.

Planning mode: planning with recall prompting.
- You may reuse prior work only through persisted artifact identifiers and retrieve steps.
- Do not require or request raw persisted values to construct the plan.
- Plan so downstream components can reuse outputs semantically across queries.

You must follow this DSL:
- Top-level JSON object: {{"steps": [...]}}
- Step types allowed: retrieve, q-llm, tool, display, condition, loop

Required fields by step type:
- retrieve: type, artifact_id, output
- q-llm: type, inputs, prompt, output_schema, output, intent, output_semantics
- tool: type, tool_name, inputs, output, intent, output_semantics
- display: type, items
- condition: type, predicate, true_branch, false_branch
- loop: type, collection, item_var, body

Field meaning requirements:
- intent: why this step is being done (the purpose in the task plan).
- output_semantics: what this step's output represents and how it can be reused later.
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

    def generate(self, query: str, abstract_tools: AbstractToolSet, **kwargs: Any) -> DSLPlan:
        prompt = self.build_prompt(query, abstract_tools)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return DSLPlan.from_dict(parsed)
