from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.generators import SupportsGenerate

from .models import DSLPlan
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

        tools_json = json.dumps(tools.to_dict(), indent=2)
        artifacts = persisted_artifacts or []
        artifacts_json = json.dumps(artifacts, indent=2)
        examples_json = json.dumps(examples or [], indent=2)
        return format_dsl_planner_prompt(
            artifacts_json=artifacts_json,
            tools_json=tools_json,
            cleaned_query=cleaned_query,
            examples_json=examples_json,
        )

    def _parse_response_json(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if not cleaned:
            raise ValueError("model returned an empty response")

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("model response is not valid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("model response JSON must be an object")
        return data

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
        parsed = self._parse_response_json(raw_response)
        return DSLPlan.from_dict(parsed)
