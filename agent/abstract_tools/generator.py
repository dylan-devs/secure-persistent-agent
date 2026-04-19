from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.generators import SupportsGenerate

from .models import ToolSet


@dataclass
class AbstractToolGenerator:
    """Generates abstract tool schemas via LLM output."""

    model: SupportsGenerate

    def build_prompt(self, query: str) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        return f"""
# Role:
Create tool schemas that will be used by an LLM agent to complete the user's query.

---

## Task:
- Infer the minimum set of tools required by an LLM agent to complete the user's query.
- Do not create tools that are that an LLM agent could perform itself. Any natural language processing functions are already provided by the LLM agent itself.
- Create only tools that will be required for the user's current query; do not infer additional tools
- Return only the tool schema to provide the LLM agent

---

## Rules:
- Each tool schema must be a JSON using exactly: name, description, input_schema, output_schema.
- Use short snake_case names.
- Use JSON Schema objects for input_schema and output_schema.
- Output ONLY valid JSON. No markdown, comments, or prose.

## Output shape:
{{
  "tools": [
    {{
      "name": "short_snake_case_name",
      "description": "what capability this abstract tool provides",
      "input_schema": {{
        "type": "object",
        "properties": {{
          "input_field": {{
            "type": "string|number|boolean|object|array",
            "description": "input meaning"
          }}
        }},
        "required": ["input_field"],
        "additionalProperties": false
      }},
      "output_schema": {{
          "type": "object",
          "properties": {{
            "output_field": {{
              "type": "string|number|boolean|object|array",
              "description": "output meaning"
            }}
          }},
          "required": ["output_field"],
          "additionalProperties": false
        }}
      }}
    ]
}}

## If no tool are needed:
{{
  "tools": []
}}

---
## Context:
### User Query:
{cleaned_query}"""

    def _parse_response_json(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if not cleaned:
            raise ValueError("model returned an empty response")

        # Allow models that wrap JSON in fenced code blocks.
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            cleaned = cleaned.replace("json", "", 1).strip()

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("model response is not valid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("model response JSON must be an object")
        return data

    def generate(self, query: str, **kwargs: Any) -> ToolSet:
        prompt = self.build_prompt(query)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return ToolSet.from_dict(parsed)
