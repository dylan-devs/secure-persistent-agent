from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.generators import SupportsGenerate
from agent.utils import parse_json_response
from dsl.parser import parse_plan
from dsl.types import DSLPlan

from .prompts import DSL_PLANNER_INSTRUCTIONS


@dataclass
class DSLPlanner:
    """Generates a DSL plan from a query and available tools."""

    model: SupportsGenerate

    def build_prompts(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        examples: list[dict[str, Any]] | None = None,
    ) -> tuple[str, str]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        developer_prompt = (DSL_PLANNER_INSTRUCTIONS
        + f"""
### Inputs:

#### Artifacts: persisted artifacts (metadata for recall; use `artifact_id` from this list in `retrieve` steps).
{persisted_artifacts}

#### Tools: tools you may call; every `tool` step's `tool_name` must match a name here exactly (if the list is non-empty).
{json.dumps(tools.to_dict(), indent=2)}

---

## Examples:
{examples}
"""
    )
        user_prompt = f"""## User query:
{cleaned_query}"""

        return developer_prompt, user_prompt

    def generate(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        examples: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> DSLPlan:
        developer_prompt, user_prompt = self.build_prompts(
            query,
            tools,
            persisted_artifacts=persisted_artifacts,
            examples=examples,
        )
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **kwargs,
        )
        parsed = parse_json_response(raw_response)
        return parse_plan(parsed)
