from __future__ import annotations

from typing import Any

from .errors import DSLValidationError
from .types import DSLPlan, PlanStep, STEP_TYPES


def parse_plan(data: dict[str, Any]) -> DSLPlan:
    """Parse plan JSON into typed plan representation."""
    if not isinstance(data, dict):
        raise DSLValidationError("plan must be a JSON object")
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list):
        raise DSLValidationError("plan.steps must be a list")
    if not raw_steps:
        raise DSLValidationError("plan.steps must contain at least one step")

    steps: list[PlanStep] = []
    for raw_step in raw_steps:
        if not isinstance(raw_step, dict):
            raise DSLValidationError("each step must be an object")
        step_type = str(raw_step.get("type", "")).strip()
        if step_type not in STEP_TYPES:
            allowed = ", ".join(sorted(STEP_TYPES))
            raise DSLValidationError(f"step.type must be one of: {allowed}")
        steps.append(PlanStep(step_type=step_type, payload=raw_step))

    return DSLPlan(steps=steps)
