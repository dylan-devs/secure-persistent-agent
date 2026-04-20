from __future__ import annotations

ABSTRACT_TOOL_PROMPT = f"""## Role:
Create tool schemas that will be used by an LLM agent to complete the user's query.

---

## Task:
- Infer the minimum set of tools required by an LLM agent to complete the user's query.
- Do not create tools that are that an LLM could perform itself. Any natural language processing functions, including parse unstructured data into structured data, are already provided by the LLM.
- Create only tools that will be required for the user's current query; do not infer additional tools.
- Return only the tool schema to provide the LLM agent.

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

## Do not force tools
If no tools are needed then the output must be:
{{
  "tools": []
}}

"""

