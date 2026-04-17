from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dsl.types import QLLMConfig


@dataclass
class _FailingStructuredGenerator:
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any:
        raise RuntimeError("q-llm step encountered but no structured generator was configured")

