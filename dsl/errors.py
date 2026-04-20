from __future__ import annotations

from dataclasses import dataclass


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


@dataclass(frozen=True)
class IFCViolation:
    """Machine-readable IFC violation."""

    step_index: int
    step_id: str | None
    step_type: str
    rule: str
    detail: str
