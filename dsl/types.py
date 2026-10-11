from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import IFCViolation

ALLOWED_OPERATORS = {"eq", "neq", "lt", "lte", "gt", "gte", "in", "exists"}
STEP_TYPES = {"retrieve", "q-llm", "tool", "display", "condition", "loop"}
DEFAULT_DOCKER_TOOL_IMAGE = "secure-persistent-agent-tool-runner:latest"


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
    """Typed step wrapper.

    Leaf fields (tool name, output, inputs, etc.) are in ``payload``.
    Nested steps for ``condition`` and ``loop`` steps are in the typed
    ``true_branch``, ``false_branch``, and ``body`` fields — never as raw
    dicts inside ``payload``.
    """

    step_type: str
    payload: dict[str, Any]
    true_branch: tuple[PlanStep, ...] = ()
    false_branch: tuple[PlanStep, ...] = ()
    body: tuple[PlanStep, ...] = ()


def _step_to_dict(step: PlanStep) -> dict[str, Any]:
    result = dict(step.payload)
    if step.step_type == "condition":
        result["true_branch"] = [_step_to_dict(s) for s in step.true_branch]
        result["false_branch"] = [_step_to_dict(s) for s in step.false_branch]
    elif step.step_type == "loop":
        result["body"] = [_step_to_dict(s) for s in step.body]
    return result


@dataclass(frozen=True)
class DSLPlan:
    """Plan model consumed by verifier/executor."""

    steps: list[PlanStep]

    def to_dict(self) -> dict[str, Any]:
        return {"steps": [_step_to_dict(step) for step in self.steps]}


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
class ToolExecutionConfig:
    """Tool invocation backend configuration."""

    mode: str = "in_process"
    image: str | None = None
    timeout_sec: int = 30
    network: str = "none"


@dataclass(frozen=True)
class DSLRuntimeConfig:
    """Top-level runtime configuration."""

    confidentiality_order: dict[str, set[str]]
    integrity_order: dict[str, set[str]]
    tool_policies: dict[str, ToolPolicy]
    display_policy: SecurityLabel
    tool_registry: dict[str, str]
    qllm: QLLMConfig
    references: dict[str, ReferenceArtifact]
    tool_execution_policies: dict[str, ToolExecutionConfig] = field(default_factory=dict)
    concrete_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    concrete_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    planning_mode: str = "concrete"
    tool_mapping_registry: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class IFCResult:
    """Result for plan-level IFC verification."""

    passed: bool
    labels: dict[str, SecurityLabel]
    violations: list[IFCViolation] = field(default_factory=list)
    rewritten_plan: DSLPlan | None = None
    display_redactions: list[dict[str, Any]] = field(default_factory=list)
    # Labels for persistent outputs are keyed by the unique producing step,
    # because the same local variable name may occur in different scopes.
    step_output_labels: dict[str, SecurityLabel] = field(default_factory=dict)


@dataclass(frozen=True)
class DSLRuntimeResult:
    """Final runtime output contract."""

    status: str
    ifc: IFCResult
    outputs: dict[str, Any]
    trace: list[dict[str, Any]] = field(default_factory=list)
