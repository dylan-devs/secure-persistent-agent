from __future__ import annotations

ABSTRACT_TOOL_PROMPT = f"""## Role:
Produce tool schemas that a downstream LLM agent will select from when building a plan to complete the user's query.

---
## Task:
- Identify the environment the query requires — such as calendar, email, files, workspace, database, travel, or banking — including cases where the query spans a small mix of domains
- Create a coherent tool suite of reusable, composable tools for that environment. The downstream planner will choose which tools from this suite to use for the current query.
- Prefer stable domain capabilities over one-off tools that encode the exact execution plan.
- Tool names and schemas must describe general environment capabilities, not the specifics of the user's query
- Do not create tools for work an LLM can perform itself. Natural-language reasoning, summarization, filtering already-loaded data, and parsing unstructured text into structured data are provided by the LLM.
- A query that requires current, live, or real-time data typically requires a tool, even if the LLM has general knowledge on the topic.
- Keep the suite compact: include the domain tools likely needed to navigate the environment, but avoid redundant tools and cap the output at 8 tools unless the query clearly requires more.
- Return only the tool schemas to provide the LLM agent.
---

## Rules:
- Each tool schema must be a JSON using exactly: name, description, input_schema, output_schema.
- Use short snake_case names.
- Use JSON Schema objects for input_schema and output_schema.
- Tool names and schemas should describe environment capabilities, e.g. read_file, search_files, create_file.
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

If the query can be completed without any tools then the output must be:

{{
  "tools": []
}}
"""

def abstract_tool_prompt(abstract_context: str | None = None) -> str:
    """Build the developer/system prompt for abstract tool generation."""
    if not (abstract_context and abstract_context.strip()):
        return ABSTRACT_TOOL_PROMPT
    return f"""{ABSTRACT_TOOL_PROMPT}
---
## Additional System Context
The following context clarifies the operational environment of the agent. Use this context to shape the types of tools generated. If the context mentions specific tools, you might want to generate them.
{abstract_context.strip()}
"""