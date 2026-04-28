from __future__ import annotations

import secrets
from typing import Any

from dsl.errors import DSLValidationError
from dsl.types import DSLPlan, PlanStep, STEP_TYPES

_STEP_ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"


def _new_step_id(existing: set[str]) -> str:
    while True:
        step_id = "".join(secrets.choice(_STEP_ID_ALPHABET) for _ in range(8))
        if step_id not in existing:
            existing.add(step_id)
            return step_id


def _assign_step_ids(
    steps: list[Any], existing: set[str], *, path: tuple[str, ...] = ("steps",)
) -> None:
    for index, step in enumerate(steps):
        step_path = ".".join((*path, str(index)))
        if not isinstance(step, dict):
            raise DSLValidationError(f"{step_path} must be an object")
        current = str(step.get("step_id", "")).strip()
        if not current or current in existing:
            step["step_id"] = _new_step_id(existing)
        else:
            existing.add(current)

        step_type = str(step.get("type", "")).strip()
        if step_type == "condition":
            true_branch = step.get("true_branch", [])
            false_branch = step.get("false_branch", [])
            if isinstance(true_branch, list):
                _assign_step_ids(
                    true_branch,
                    existing,
                    path=(*path, str(index), "true_branch"),
                )
            if isinstance(false_branch, list):
                _assign_step_ids(
                    false_branch,
                    existing,
                    path=(*path, str(index), "false_branch"),
                )
            continue
        if step_type == "loop":
            body = step.get("body", [])
            if isinstance(body, list):
                _assign_step_ids(body, existing, path=(*path, str(index), "body"))


def _parse_step(raw_step: dict[str, Any]) -> PlanStep:
    if not isinstance(raw_step, dict):
        raise DSLValidationError("each step must be an object")
    step_type = str(raw_step.get("type", "")).strip()
    if step_type not in STEP_TYPES:
        allowed = ", ".join(sorted(STEP_TYPES))
        raise DSLValidationError(f"step.type must be one of: {allowed}")

    payload = dict(raw_step)
    true_branch: tuple[PlanStep, ...] = ()
    false_branch: tuple[PlanStep, ...] = ()
    body: tuple[PlanStep, ...] = ()

    if step_type == "condition":
        true_branch = tuple(_parse_step(s) for s in payload.pop("true_branch", []))
        false_branch = tuple(_parse_step(s) for s in payload.pop("false_branch", []))
    elif step_type == "loop":
        body = tuple(_parse_step(s) for s in payload.pop("body", []))

    return PlanStep(
        step_type=step_type,
        payload=payload,
        true_branch=true_branch,
        false_branch=false_branch,
        body=body,
    )


def parse_plan(data: dict[str, Any]) -> DSLPlan:
    """Parse plan JSON into typed plan representation."""
    if not isinstance(data, dict):
        raise DSLValidationError("plan must be a JSON object")
    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list):
        raise DSLValidationError("plan.steps must be a list")
    if not raw_steps:
        raise DSLValidationError("plan.steps must contain at least one step")
    _assign_step_ids(raw_steps, set())
    return DSLPlan(steps=[_parse_step(step) for step in raw_steps])
