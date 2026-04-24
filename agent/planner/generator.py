from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.generators import SupportsGenerate
from agent.utils import parse_json_response
from dsl.errors import DSLRuntimeError, DSLValidationError
from dsl.parser import parse_plan
from dsl.types import DSLPlan

from .prompts import planner_prompt


@dataclass
class DSLPlanner:
    """Generates a DSL plan from a query and available tools."""

    model: SupportsGenerate

    def _build_prompts(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        planner_context: str | None = None,
    ) -> tuple[str, str]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        developer_prompt = planner_prompt(
            persisted_artifacts, tools, planner_context=planner_context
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
        planner_context: str | None = None,
        **kwargs: Any,
    ) -> DSLPlan:
        developer_prompt, user_prompt = self._build_prompts(
            query,
            tools,
            persisted_artifacts=persisted_artifacts,
            planner_context=planner_context,
        )
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **kwargs,
        )
        try:
            parsed = parse_json_response(raw_response)
            return parse_plan(parsed)
        except DSLRuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize planner failures
            snippet = (raw_response or "")[:200].replace("\n", " ")
            raise DSLValidationError(
                f"planner produced invalid plan output: {exc} (raw head: {snippet!r})"
            ) from exc
