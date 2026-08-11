from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any


class DSLRuntimeError(Exception):
    """Base class for DSL runtime failures."""


class DSLConfigError(DSLRuntimeError):
    """Raised when DSL configuration is invalid."""


class DSLValidationError(DSLRuntimeError):
    """Raised when a plan fails syntactic or scope validation."""


class IFCVerificationError(DSLRuntimeError):
    """Raised when plan verification fails or cannot proceed due to setup issues."""

    def __init__(
        self,
        message: str,
        *,
        violations: list[IFCViolation] | None = None,
    ) -> None:
        super().__init__(message)
        self.violations = list(violations or [])


class DSLExecutionError(DSLRuntimeError):
    """Raised when execution fails after successful verification."""


class SchemaValidationError(DSLExecutionError):
    """Raised when a value does not satisfy a configured schema."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str,
        step_id: str | None,
        schema: dict[str, Any],
        value: Any,
        validation_errors: list[str],
    ) -> None:
        super().__init__(message)
        self.tool_name = tool_name
        self.step_id = step_id
        self.schema = schema
        self.value = value
        self.validation_errors = list(validation_errors)


class ConcreteToolInputSchemaError(SchemaValidationError):
    """Raised when concrete tool input does not match schema."""


class ConcreteToolOutputSchemaError(SchemaValidationError):
    """Raised when concrete tool output does not match schema."""


class AbstractToolInputSchemaError(SchemaValidationError):
    """Raised when abstract tool input does not match schema."""


class AbstractToolOutputSchemaError(SchemaValidationError):
    """Raised when abstract tool output does not match schema."""


class ToolMappingError(DSLExecutionError):
    """Raised when abstract/concrete mapping function execution fails."""

    def __init__(
        self,
        message: str,
        *,
        abstract_tool_name: str,
        concrete_tool_name: str,
        step_id: str | None,
        cause: Exception,
    ) -> None:
        super().__init__(message)
        self.abstract_tool_name = abstract_tool_name
        self.concrete_tool_name = concrete_tool_name
        self.step_id = step_id
        self.cause = cause


class ToolMappingInputError(ToolMappingError):
    """Raised when input mapping function execution fails."""


class ToolMappingOutputError(ToolMappingError):
    """Raised when output mapping function execution fails."""


class ToolExecutionError(DSLExecutionError):
    """Raised when tool implementation throws during execution."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str,
        step_id: str | None,
        inputs: dict[str, Any],
        cause: Exception,
        trace_snapshot: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.tool_name = tool_name
        self.step_id = step_id
        self.inputs = dict(inputs)
        self.cause = cause
        self.trace_snapshot = (
            [dict(s) for s in trace_snapshot] if trace_snapshot is not None else None
        )


class QLLMExecutionError(DSLExecutionError):
    """Raised when a q-llm step fails (client/API error or output does not match output_schema)."""

    def __init__(
        self,
        message: str,
        *,
        step_id: str | None,
        cause: Exception | None = None,
        output_schema: dict[str, Any] | None = None,
        trace_snapshot: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.step_id = step_id
        self.cause = cause
        self.output_schema = deepcopy(output_schema) if output_schema is not None else None
        self.trace_snapshot = (
            [dict(s) for s in trace_snapshot] if trace_snapshot is not None else None
        )


@dataclass(frozen=True)
class IFCViolation:
    """Machine-readable IFC violation."""

    step_index: int
    step_id: str | None
    step_type: str
    rule: str
    detail: str
