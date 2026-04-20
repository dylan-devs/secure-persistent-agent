from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.generators import SupportsGenerate
from agent.utils import parse_json_response
from dsl.plan.parser import parse_plan
from dsl.types import DSLPlan

from .prompts import format_dsl_planner_prompt


@dataclass
class DSLPlanner:
    """Generates a DSL plan from a query and available tools."""

    model: SupportsGenerate

    def build_prompt(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        examples: list[dict[str, Any]] | None = None,
    ) -> str:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        return format_dsl_planner_prompt(
            artifacts_json=json.dumps(persisted_artifacts or [], indent=2),
            tools_json=json.dumps(tools.to_dict(), indent=2),
            cleaned_query=cleaned_query,
            examples_json=json.dumps(examples or [], indent=2),
        )

    def generate(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        examples: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> DSLPlan:
        prompt = self.build_prompt(
            query,
            tools,
            persisted_artifacts=persisted_artifacts,
            examples=examples,
        )
        raw_response = self.model.generate(prompt, **kwargs)
        parsed = parse_json_response(raw_response)
        return parse_plan(parsed)
