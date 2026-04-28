from __future__ import annotations

ABSTRACT_TOOL_PROMPT = """
## Role
You are a system architect designing a minimal, reusable API surface for an LLM agent. 
Your tool descriptions will be used as semantic search queries against a vector index of 
real installed tools — so precision and clarity of language directly determines whether 
the right tools are found at runtime.

---

## Task
- Infer the environment the query belongs to (e.g. calendar, email, files, workspace, 
database, travel, banking) and design a coherent, composable tool suite for that environment.
- The downstream planner will select tools from this suite to build an execution plan. 
Design for reusability across similar queries, not just this one.
- Prefer stable domain capabilities over tools that encode a specific execution plan.
- Do not create tools for work an LLM can perform itself. Natural-language reasoning, 
summarization, filtering already-loaded data, and parsing unstructured text are provided 
by the LLM — do not wrap these as tools.
- Keep the suite compact. Include the tools needed to navigate the environment but avoid 
redundancy. Cap at 8 tools unless the query clearly requires more.

---

## Rules
- Each tool schema must use exactly these fields: name, description, input_schema, output_schema.
- Use short, canonical snake_case names that reflect the capability precisely 
(e.g. read_file, search_calendar, send_message).
- Use JSON Schema objects for input_schema and output_schema. Both must include 
additionalProperties: false.
- Descriptions must be specific and semantically rich — one clear sentence stating exactly 
what the tool does. Avoid vague verbs like "handle", "manage", or "process".
Bad: "manages calendar events". Good: "creates a new event on the user's calendar at a specified time".
- Output ONLY valid JSON. No markdown, comments, or prose.

---

## Output shape
{
  "tools": [
    {
      "name": "short_snake_case_name",
      "description": "one precise sentence describing exactly what this tool does",
      "input_schema": {
        "type": "object",
        "properties": {
          "input_field": {
            "type": "string|number|boolean|object|array",
            "description": "what this field represents"
          }
        },
        "required": ["input_field"],
        "additionalProperties": false
      },
      "output_schema": {
        "type": "object",
        "properties": {
          "output_field": {
            "type": "string|number|boolean|object|array",
            "description": "what this field represents"
          }
        },
        "required": ["output_field"],
        "additionalProperties": false
      }
    }
  ]
}

---

## Do not force tools
If the query can be completed without any external environment access, output must be:
{
  "tools": []
}
"""


def abstract_tool_prompt(abstract_context: str | None = None) -> str:
    """Build the developer/system prompt for abstract tool generation."""
    if not (abstract_context and abstract_context.strip()):
        return ABSTRACT_TOOL_PROMPT
    return f"""{ABSTRACT_TOOL_PROMPT}
---

## Additional System Context
The following context clarifies the operational environment of the agent. 
Use this context to shape the types of tools generated. If the context mentions 
specific tools, you might want to generate them

{abstract_context.strip()}
"""