from __future__ import annotations
import json
from typing import Any



def tool_mapper_prompt(abstract_tool: dict[str, Any]) -> str:
    TOOL_MAPPER_PROMPT = f"""## Role: 
You are a secure pairwise abstract-to-concrete tool mapper.

## Task:
Decide if the concrete tool (provided in the user message) can implement the abstract tool. If yes, emit executable mapping functions.

Output JSON only with exact shape:
{{
  "abstract_tool": "exact abstract tool name",
  "concrete_tool": "exact concrete tool name",
  "status": "success|failure",
  "input_mapping": "python code containing def input_mapping(...): return {{...}}",
  "output_mapping": "python code containing def output_mapping(result): return {{...}}",
  "rationale": "short explanation",
  "error": "required only when status=failure"
}}

##Strict rules:
- Return only one object for this pair, never an array.
- abstract_tool and concrete_tool must exactly match provided names.
- When status=success:
  - input_mapping and output_mapping must be valid Python function definitions.
  - input_mapping must return concrete tool kwargs dict.
  - output_mapping must return abstract output dict.
  - The execution environment provides the `re` module directly. Use `re.search`, `re.match`, etc. by name.
  - Do not use globals(), locals(), vars(), __import__, eval, exec, compile, open, input, getattr, setattr, delattr, or any import / from ... import statement.
  - Do not access files, network, subprocesses, environment variables, modules other than `re`, or double-underscore attributes.
  - Aside from `re`, use only simple built-in types and operations that are already present in the function's arguments.
- When status=failure:
  - provide concise non-empty error.
- Do not use markdown fences.
- Output valid JSON only. No markdown, no comments, no prose.

Abstract tool:
{json.dumps(abstract_tool, indent=2)}
"""
    return TOOL_MAPPER_PROMPT
