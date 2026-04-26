from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.errors import InvalidModelResponseError
from agent.generators import SupportsGenerate
from agent.utils import parse_json_response

from .models import ToolSet

from .prompts import ABSTRACT_TOOL_PROMPT


@dataclass
class AbstractToolGenerator:
    """Generates abstract tool schemas from a user query via an LLM."""

    model: SupportsGenerate

    def _build_prompts(self, query: str) -> tuple[str, str]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")

        developer_prompt = ABSTRACT_TOOL_PROMPT
        user_prompt = f"""## User query:
{cleaned_query}"""
        return developer_prompt, user_prompt

    def generate(self, query: str, **kwargs: Any) -> ToolSet:
        developer_prompt, user_prompt = self._build_prompts(query)
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **kwargs,
        )
        try:
            parsed = parse_json_response(raw_response)
            return ToolSet.from_dict(parsed)
        except ValueError as exc:
            snippet = (raw_response or "")[:200].replace("\n", " ")
            raise InvalidModelResponseError(
                f"abstract tool model produced invalid output: {exc} (raw head: {snippet!r})",
                stage="abstract_tools",
            ) from exc
