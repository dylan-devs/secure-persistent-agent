from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.generators import SupportsGenerate
from agent.utils import parse_json_response

from .models import ToolSet


@dataclass
class AbstractToolGenerator:
    """Generates abstract tool schemas from a user query via an LLM."""

    model: SupportsGenerate

    def build_prompt(self, query: str) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        return f"""# Role:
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

## If no tools are needed:
{{
  "tools": []
}}

---
## Context:
### User Query:
{cleaned_query}"""

    def generate(self, query: str, **kwargs: Any) -> ToolSet:
        prompt = self.build_prompt(query)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = parse_json_response(raw_response)
        return ToolSet.from_dict(parsed)
