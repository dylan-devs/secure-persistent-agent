from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.errors import InvalidModelResponseError
from agent.generators import SupportsGenerate
from agent.utils import parse_json_response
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
        prior_queries: list[dict[str, Any]] | None = None,
        planner_context: str | None = None,
        include_artifact_values: bool = False,
    ) -> tuple[str, str]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        developer_prompt = planner_prompt(
            persisted_artifacts,
            tools,
            prior_queries=prior_queries,
            planner_context=planner_context,
            include_artifact_values=include_artifact_values,
        )
        user_prompt = f"""## Current user query
{cleaned_query}"""

        return developer_prompt, user_prompt

    def generate(
        self,
        query: str,
        tools: ToolSet,
        *,
        persisted_artifacts: list[dict[str, Any]] | None = None,
        prior_queries: list[dict[str, Any]] | None = None,
        planner_context: str | None = None,
        include_artifact_values: bool = False,
        **llm_kwargs: Any,
    ) -> DSLPlan:
        """``llm_kwargs`` are passed through to the underlying ``model.generate`` (e.g. max_tokens, temperature)."""
        developer_prompt, user_prompt = self._build_prompts(
            query,
            tools,
            persisted_artifacts=persisted_artifacts,
            prior_queries=prior_queries,
            planner_context=planner_context,
            include_artifact_values=include_artifact_values,
        )
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **llm_kwargs,
        )
        try:
            parsed = parse_json_response(raw_response)
        except ValueError as exc:
            snippet = (raw_response or "")[:200].replace("\n", " ")
            raise InvalidModelResponseError(
                f"planner model produced invalid output: {exc} (raw head: {snippet!r})",
                stage="planner",
            ) from exc

        return parse_plan(parsed)
