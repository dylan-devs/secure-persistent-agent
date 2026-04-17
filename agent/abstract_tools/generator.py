from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.generators import SupportsGenerate

from .models import AbstractToolSet


@dataclass
class AbstractToolGenerator:
    """Generates abstract tool schemas via LLM output."""

    model: SupportsGenerate

    def build_prompt(self, query: str) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        return f"""Role: You design abstract tool schemas for a planning agent.
Given:
- A user query describing a goal.
Task:
- Infer the minimum set of abstract tools needed to satisfy that goal.
- Each tool must describe capability only (no implementation details).
- Prefer the smallest sufficient capability set. Do not create tools for generic synthesis, summarization,
  formatting, ranking, classification, extraction, or transformation that can be handled by q-llm steps.
- Prefer broad, reusable capabilities that are likely to map to common concrete tools.
- Avoid over-specific or pipeline-fragmenting tools (for example, do not add a separate `fetch_web_page`
  tool for general "learn latest info" queries unless the user explicitly asks to fetch a specific URL).
- For general web-information queries, prefer a single search-style capability that returns useful result
  records rather than introducing extra fetch/parsing tools.
- Return tools in JSON using exactly: name, description, input_schema, output_schema.
Rules:
- Use short snake_case names.
- Make schemas specific enough for downstream mapping to concrete tools, but do not require niche inputs
  or outputs that are unnecessary for the user goal.
- Use JSON Schema objects for input_schema and output_schema.
- Output ONLY valid JSON. No markdown, comments, or prose.

Output shape:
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

User query:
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

    def generate(self, query: str, **kwargs: Any) -> AbstractToolSet:
        prompt = self.build_prompt(query)
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = self._parse_response_json(raw_response)
        return AbstractToolSet.from_dict(parsed)
