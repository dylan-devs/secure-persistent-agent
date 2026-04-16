from __future__ import annotations

from typing import Any, Callable, Protocol

from dsl.types import QLLMConfig

ToolCallable = Callable[..., Any]


class SupportsStructuredGenerate(Protocol):
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any: ...

