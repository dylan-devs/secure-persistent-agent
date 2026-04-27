from __future__ import annotations

ABSTRACT_TOOL_PROMPT = f"""## Role:
Create a reusable abstract tool suite that will be used by an LLM agent to complete the user's query.

---

## Task:
- Infer the kind of environment the query belongs to, such as calendar, email, files, workspace, database-like records, travel, banking, or a small mix of those domains.
- Create a coherent palette of reusable, composable abstract tools for that environment. The downstream planner will choose which tools from this suite to use for the current query.
- Prefer stable domain capabilities over one-off tools that encode the exact execution plan.
- Do not create tools for work an LLM can perform itself. Natural-language reasoning, summarization, filtering already-loaded data, and parsing unstructured text into structured data are provided by the LLM.
- Keep the suite compact: include the domain tools likely needed to navigate the environment, but avoid redundant tools and cap the output at 8 tools unless the query clearly requires more.
- Return only the tool schemas to provide the LLM agent.

---

## Rules:
- Each tool schema must be a JSON using exactly: name, description, input_schema, output_schema.
- Use short snake_case names.
- Use JSON Schema objects for input_schema and output_schema.
- Tool names and schemas should describe environment capabilities, e.g. search_calendar_events, get_calendar_event, list_event_attendees, search_emails, read_file, update_record.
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
If the query can be completed without any external environment access then the output must be:
{{
  "tools": []
}}

"""

