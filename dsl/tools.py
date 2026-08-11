from __future__ import annotations

from typing import Any, Iterator

from .types import DSLPlan, PlanStep


def iter_tool_names(plan: DSLPlan | dict[str, Any]) -> Iterator[str]:
    """Yield tool_name values from every tool step in a plan.

    This is the single DSL-owned traversal for where tool names live in raw
    plan dictionaries and typed ``DSLPlan`` instances, including condition and
    loop branches.
    """
    if isinstance(plan, DSLPlan):
        yield from _iter_tool_names_from_steps(plan.steps)
        return
    if isinstance(plan, dict):
        raw_steps = plan.get("steps", [])
        if isinstance(raw_steps, list):
            yield from _iter_tool_names_from_raw_steps(raw_steps)


def collect_tool_step_names(plan: DSLPlan | dict[str, Any]) -> set[str]:
    """Return the set of non-empty tool_name values referenced by a plan."""
    return {name for name in iter_tool_names(plan) if name}


def _iter_tool_names_from_steps(steps: list[PlanStep] | tuple[PlanStep, ...]) -> Iterator[str]:
    for step in steps:
        if step.step_type == "tool":
            tool_name = str(step.payload.get("tool_name", "")).strip()
            if tool_name:
                yield tool_name
            continue
        if step.step_type == "condition":
            yield from _iter_tool_names_from_steps(step.true_branch)
            yield from _iter_tool_names_from_steps(step.false_branch)
            continue
        if step.step_type == "loop":
            yield from _iter_tool_names_from_steps(step.body)


def _iter_tool_names_from_raw_steps(steps: list[Any]) -> Iterator[str]:
    for step in steps:
        if not isinstance(step, dict):
            continue
        step_type = str(step.get("type", "")).strip()
        if step_type == "tool":
            tool_name = str(step.get("tool_name", "")).strip()
            if tool_name:
                yield tool_name
            continue
        if step_type == "condition":
            true_branch = step.get("true_branch", [])
            false_branch = step.get("false_branch", [])
            if isinstance(true_branch, list):
                yield from _iter_tool_names_from_raw_steps(true_branch)
            if isinstance(false_branch, list):
                yield from _iter_tool_names_from_raw_steps(false_branch)
            continue
        if step_type == "loop":
            body = step.get("body", [])
            if isinstance(body, list):
                yield from _iter_tool_names_from_raw_steps(body)
