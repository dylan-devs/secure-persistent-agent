from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import IFCViolation

ALLOWED_OPERATORS = {"eq", "neq", "lt", "lte", "gt", "gte", "in", "exists"}
STEP_TYPES = {"retrieve", "q-llm", "tool", "display", "condition", "loop"}


@dataclass(frozen=True)
class SecurityLabel:
    """Dual-lattice label (confidentiality, integrity)."""

    confidentiality: str
    integrity: str


@dataclass(frozen=True)
class ToolPolicy:
    """IFC policy for a concrete tool."""

    tool_name: str
    input_label: SecurityLabel
    output_label: SecurityLabel


@dataclass(frozen=True)
class Predicate:
    """Condition predicate."""

    op: str
    left: Any | None = None
    right: Any | None = None
    value: Any | None = None


@dataclass(frozen=True)
class PlanStep:
    """Typed step wrapper while preserving original payload."""

    step_type: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class DSLPlan:
    """Plan model consumed by verifier/executor."""

    steps: list[PlanStep]

    def to_dict(self) -> dict[str, Any]:
        return {"steps": [step.payload for step in self.steps]}


@dataclass(frozen=True)
class ReferenceArtifact:
    """Persisted reference value with label and planner-visible metadata."""

    artifact_id: str
    value: Any
    label: SecurityLabel
    abstract_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class QLLMConfig:
    """Quarantine LLM runtime config."""

    provider: str
    model: str
    enforce_output_schema: bool = True
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DSLRuntimeConfig:
    """Top-level runtime configuration."""

    confidentiality_order: dict[str, set[str]]
    integrity_order: dict[str, set[str]]
    tool_policies: dict[str, ToolPolicy]
    tool_registry: dict[str, str]
    qllm: QLLMConfig
    references: dict[str, ReferenceArtifact]
    concrete_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    concrete_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Backwards-compatible alias. Prefer concrete_tool_output_schemas.
    tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    planning_mode: str = "concrete"
    tool_mapping_registry: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class IFCResult:
    """Result for plan-level IFC verification."""

    passed: bool
    labels: dict[str, SecurityLabel]
    violations: list[IFCViolation] = field(default_factory=list)


@dataclass(frozen=True)
class DSLRuntimeResult:
    """Final runtime output contract."""

    status: str
    ifc: IFCResult
    outputs: dict[str, Any]
    trace: list[dict[str, Any]] = field(default_factory=list)
