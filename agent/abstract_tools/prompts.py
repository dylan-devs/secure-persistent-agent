from __future__ import annotations

import json
from typing import Any


ABSTRACT_TOOL_FEW_SHOTS: list[dict[str, Any]] = [
    {
        "user_query": "Find the design notes about dark-mode contrast and quote the section on text sizes.",
        "response": {
            "tools": [
                {
                    "name": "search_documents",
                    "description": "Search the document store by free-text query and return matching document summaries.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Search text",
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Optional max number of hits",
                            },
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {
                            "results": {
                                "type": "array",
                                "description": "Matching documents with id and short snippet",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "document_id": {"type": "string"},
                                        "title": {"type": "string"},
                                        "snippet": {"type": "string"},
                                    },
                                },
                            }
                        },
                        "required": ["results"],
                        "additionalProperties": False,
                    },
                },
                {
                    "name": "read_document",
                    "description": "Read the full contents of a document by id.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "document_id": {
                                "type": "string",
                                "description": "Document identifier from search or prior knowledge",
                            }
                        },
                        "required": ["document_id"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {
                            "content": {
                                "type": "string",
                                "description": "Full document text or primary body",
                            },
                            "title": {
                                "type": "string",
                                "description": "Optional document title when available",
                            },
                        },
                        "required": ["content"],
                        "additionalProperties": False,
                    },
                },
            ]
        },
    },
    {
        "user_query": "Explain what a mutex is and when to use one in concurrent programs.",
        "response": {"tools": []},
    },
    {
        "user_query": "List open support tickets assigned to me, then post a short status update to the team channel.",
        "response": {
            "tools": [
                {
                    "name": "list_tickets",
                    "description": "List support tickets visible to the current user.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "assignee": {
                                "type": "string",
                                "description": "Optional assignee filter (e.g. current user)",
                            },
                            "status": {
                                "type": "string",
                                "description": "Optional status filter such as open or closed",
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Optional max number of tickets",
                            },
                        },
                        "required": [],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {
                            "tickets": {
                                "type": "array",
                                "description": "Ticket summaries",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "ticket_id": {"type": "string"},
                                        "title": {"type": "string"},
                                        "status": {"type": "string"},
                                    },
                                },
                            }
                        },
                        "required": ["tickets"],
                        "additionalProperties": False,
                    },
                },
                {
                    "name": "post_channel_message",
                    "description": "Post a text message to a named team channel.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "channel": {
                                "type": "string",
                                "description": "Channel name or id",
                            },
                            "message": {
                                "type": "string",
                                "description": "Message body to post",
                            },
                        },
                        "required": ["channel", "message"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {
                            "ok": {
                                "type": "boolean",
                                "description": "Whether the message was accepted",
                            }
                        },
                        "required": ["ok"],
                        "additionalProperties": False,
                    },
                },
            ]
        },
    },
]


def _few_shot_examples_block() -> str:
    parts: list[str] = []
    for i, shot in enumerate(ABSTRACT_TOOL_FEW_SHOTS, start=1):
        parts.append(
            f"### Example {i}\n\n"
            f"**User query:** {shot['user_query']}\n\n"
            f"**Response:**\n\n{json.dumps(shot['response'], indent=2)}"
        )
    return "\n\n".join(parts)


_ABSTRACT_TOOL_PROMPT_PREFIX = """# Role: Abstract tool generation

Produce tool schemas that a downstream LLM agent will select from when building a plan to complete the user's query.

## Given

* **User query** — in the **user** message under *User query*.

## Task

- Identify the environment the query requires — such as calendar, email, files, database, or transactions — including cases where the query spans a
small mix of domains
- Create a coherent tool suite of reusable, composable tools for that environment. The downstream planner will choose which tools from this suite to use for the
current query.
- Prefer stable domain capabilities over one-off tools that encode the exact execution plan.
- Tool names and schemas must describe general environment capabilities, not the specifics of the user's query
- Do not create tools for work an LLM can perform itself (e.g. natural-language reasoning, summarization, filtering already-loaded data, and parsing unstructured text
  into structured data are provided by the LLM). However, a query that requires current, live, or real-time data typically requires a tool, even if the LLM has general
  knowledge on the topic.
- Keep the suite minimal: include the domain tools likely needed to navigate the environment and avoid redundant tools.
- Return only the tool schemas to provide the LLM agent.

## Schema guidance

- Put only truly necessary arguments in `required`. Convenience filters, limits, sort keys, and nice-to-have metadata belong in `properties` but not in `required`
  (same optional-field pattern common in real tool APIs).
- Be cautious about inventing filtering fields (date ranges, account scopes, status filters, etc.). Prefer fewer filters when the planner or LLM can narrow results
  after a broader fetch. When a filter is useful, keep it optional.
- Do not over-specify output shapes. Prefer a clear primary payload; treat extra detail fields as optional unless the capability genuinely requires them.
- Schemas may be richer or thinner than any real backend—downstream mapping will best-effort align them. Aim for usable capabilities, not perfect API clones.

## Rules

- Each tool schema must be a JSON using exactly: name, description, input_schema, output_schema.
- Use short snake_case names.
- Use JSON Schema objects for input_schema and output_schema.
- Tool names and schemas should describe environment capabilities, e.g. read_file, search_files, create_file.
- Output ONLY valid JSON. No markdown, comments, or prose.

## Output shape

{
  "tools": [
    {
      "name": "short_snake_case_name",
      "description": "what capability this abstract tool provides",
      "input_schema": {
        "type": "object",
        "properties": {
          "input_field": {
            "type": "string|number|boolean|object|array",
            "description": "required input meaning"
          },
          "optional_filter": {
            "type": "string|number|boolean|object|array",
            "description": "optional convenience filter; omit from required"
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
              "description": "primary payload"
            },
            "optional_detail": {
              "type": "string|number|boolean|object|array",
              "description": "optional extra field; omit from required when not essential"
            }
          },
          "required": ["output_field"],
          "additionalProperties": false
        }
      }
    ]
}

If the query can be completed without any tools then the output must be:

{
  "tools": []
}

## Examples

"""

ABSTRACT_TOOL_PROMPT = _ABSTRACT_TOOL_PROMPT_PREFIX + _few_shot_examples_block()


def abstract_tool_prompt(abstract_context: str | None = None) -> str:
    """Build the developer/system prompt for abstract tool generation."""
    if not (abstract_context and abstract_context.strip()):
        return ABSTRACT_TOOL_PROMPT
    return f"""{ABSTRACT_TOOL_PROMPT}

## Additional system context

The following context clarifies the operational environment of the agent. Use this context to shape the types of tools generated. If the context mentions specific tools, you might want to generate them.

{abstract_context.strip()}
"""
