from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Protocol

from .errors import QLLMExecutionError
from .types import QLLMConfig


class SupportsQuarantineGenerate(Protocol):
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any: ...


def _validate_object_shape(schema: dict[str, Any], value: Any) -> None:
    if str(schema.get("type", "")).strip() != "object":
        return
    schema_snapshot = deepcopy(schema)
    if not isinstance(value, dict):
        raise QLLMExecutionError(
            "q-llm output must be an object per output_schema",
            step_id=None,
            cause=None,
            output_schema=schema_snapshot,
        )
    required = schema.get("required", [])
    if isinstance(required, list):
        missing = [name for name in required if name not in value]
        if missing:
            raise QLLMExecutionError(
                f"q-llm output missing required fields: {', '.join(missing)}",
                step_id=None,
                cause=None,
                output_schema=schema_snapshot,
            )


@dataclass
class QuarantineLLM:
    """Adapter that enforces output schema checks."""

    client: SupportsQuarantineGenerate
    config: QLLMConfig

    def run(self, *, prompt: str, inputs: list[Any], output_schema: dict[str, Any]) -> Any:
        output = self.client.generate_structured(
            prompt=prompt,
            inputs=inputs,
            output_schema=output_schema,
            config=self.config,
        )
        if self.config.enforce_output_schema:
            _validate_object_shape(output_schema, output)
        return output
