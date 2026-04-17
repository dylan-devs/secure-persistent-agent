from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import AbstractToolSet
from agent.generators import SupportsGenerate
from agent.planner import DSLPlan

from .models import ConcreteToolSet, ToolMappingSet


@dataclass
class ToolMapper:
    """LLM-based mapper from abstract tool schemas to concrete tools."""

    model: SupportsGenerate

    def build_prompt(
        self,
        query: str,
        abstract_tools: AbstractToolSet,
        concrete_tools: ConcreteToolSet,
        plan: DSLPlan | None = None,
    ) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        abstract_tools_json = json.dumps(abstract_tools.to_dict(), indent=2)
        concrete_tools_json = json.dumps(concrete_tools.to_dict(), indent=2)
        plan_json = json.dumps(plan.to_dict(), indent=2) if plan else "{}"

        return f"""Role: You are a secure tool-mapping model.
Task: Match each abstract tool to the best concrete tool candidate and map schema fields.

Goal:
- Determine whether each abstract tool is implementable by available concrete tools.
- If implementable, provide full input and output field mappings.
- If not implementable, still choose the nearest concrete candidate and explain gaps.

Output JSON only, with exact shape:
{{
  "mappings": [
    {{
      "abstract_tool": "name_of_abstract_tool",
      "concrete_tool": "name_of_concrete_tool",
      "compatible": true,
      "input_mapping": {{
        "abstract_input_field": "concrete_input_field"
      }},
      "output_mapping": {{
        "abstract_output_field": "concrete_output_field"
      }},
      "gaps": ["list specific missing capability or schema mismatches"],
      "rationale": "brief reason for this match and mapping choices"
    }}
  ]
}}

Strict rules:
- Include one mapping object for every abstract tool.
- abstract_tool and concrete_tool must reference existing tool names.
- For compatible=true, input_mapping and output_mapping must be complete and non-empty.
- Prefer semantic equivalence over name similarity.
- Avoid speculative transforms. If direct field mapping is not possible, set compatible=false and list gaps.
- Do not add keys outside the required shape.
- Output valid JSON only. No markdown, no comments, no prose.

User query:
{cleaned_query}

Abstract tools:
{abstract_tools_json}

Concrete tools:
{concrete_tools_json}

Plan context (to preserve plan executability intent):
{plan_json}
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
        concrete_tools: ConcreteToolSet,
        *,
        plan: DSLPlan | None = None,
        **kwargs: Any,
    ) -> ToolMappingSet:
        prompt = self.build_prompt(
            query=query,
            abstract_tools=abstract_tools,
            concrete_tools=concrete_tools,
            plan=plan,
        )
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return ToolMappingSet.from_dict(parsed, expected_abstract_tools=abstract_tools)
