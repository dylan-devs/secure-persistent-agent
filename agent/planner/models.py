from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ALLOWED_OPERATORS = {"eq", "neq", "lt", "lte", "gt", "gte", "in", "exists"}
STEP_TYPES = {"retrieve", "q-llm", "tool", "display", "condition", "loop"}


def _require_fields(step: dict[str, Any], required: set[str], *, step_type: str) -> None:
    missing = required - set(step)
    if missing:
        missing_str = ", ".join(sorted(missing))
        raise ValueError(f"{step_type} step missing required fields: {missing_str}")


def _validate_predicate(predicate: Any) -> None:
    if not isinstance(predicate, dict):
        raise ValueError("condition.predicate must be an object")
    _require_fields(predicate, {"op"}, step_type="predicate")
    op = str(predicate.get("op", "")).strip()
    if op not in ALLOWED_OPERATORS:
        raise ValueError(f"predicate.op must be one of: {', '.join(sorted(ALLOWED_OPERATORS))}")

    if op == "exists":
        if "value" not in predicate:
            raise ValueError("exists predicate must include `value`")
        return

    if "left" not in predicate or "right" not in predicate:
        raise ValueError("predicate must include both `left` and `right` for non-exists operators")


def _validate_step(step: Any) -> None:
    if not isinstance(step, dict):
        raise ValueError("each step must be an object")

    step_type = str(step.get("type", "")).strip()
    if step_type not in STEP_TYPES:
        raise ValueError(f"step.type must be one of: {', '.join(sorted(STEP_TYPES))}")

    if step_type == "retrieve":
        _require_fields(step, {"type", "artifact_id", "output"}, step_type=step_type)
        return

    if step_type == "q-llm":
        _require_fields(
            step,
            {"type", "inputs", "prompt", "output_schema", "output", "intent", "output_semantics"},
            step_type=step_type,
        )
        return

    if step_type == "tool":
        _require_fields(
            step,
            {"type", "tool_name", "inputs", "output", "intent", "output_semantics"},
            step_type=step_type,
        )
        return

    if step_type == "display":
        _require_fields(step, {"type", "items"}, step_type=step_type)
        if not isinstance(step.get("items"), list):
            raise ValueError("display.items must be a list")
        return

    if step_type == "condition":
        _require_fields(step, {"type", "predicate", "true_branch", "false_branch"}, step_type=step_type)
        _validate_predicate(step["predicate"])
        true_branch = step["true_branch"]
        false_branch = step["false_branch"]
        if not isinstance(true_branch, list) or not isinstance(false_branch, list):
            raise ValueError("condition branches must be lists of steps")
        for branch_step in true_branch:
            _validate_step(branch_step)
        for branch_step in false_branch:
            _validate_step(branch_step)
        return

    _require_fields(step, {"type", "collection", "item_var", "body"}, step_type=step_type)
    body = step["body"]
    if not isinstance(body, list):
        raise ValueError("loop.body must be a list of steps")
        for body_step in body:
            _validate_step(body_step)


@dataclass(frozen=True)
class DSLPlan:
    """Minimal JSON DSL plan representation."""

    steps: list[dict[str, Any]]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DSLPlan":
        if not isinstance(data, dict):
            raise ValueError("plan must be a JSON object")
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            raise ValueError("plan.steps must be a list")
        if not raw_steps:
            raise ValueError("plan.steps must contain at least one step")

        for step in raw_steps:
            _validate_step(step)
        return cls(steps=raw_steps)

    def to_dict(self) -> dict[str, Any]:
        return {"steps": self.steps}
