from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from dsl.attr_path import parse_attr_path
from dsl.errors import DSLValidationError
from dsl.types import ALLOWED_OPERATORS, DSLPlan, PlanStep, STEP_TYPES


def _require_fields(step: dict[str, Any], required: set[str], *, step_type: str) -> None:
    missing = required - set(step)
    if missing:
        missing_str = ", ".join(sorted(missing))
        raise DSLValidationError(f"{step_type} step missing required fields: {missing_str}")


def _read_var_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, str):
        return refs
    if isinstance(value, list):
        for item in value:
            refs.update(_read_var_refs(item))
        return refs
    if isinstance(value, dict):
        if set(value.keys()) == {"var"} and isinstance(value["var"], str):
            refs.add(value["var"])
            return refs
        if set(value.keys()) == {"attr"} and isinstance(value["attr"], dict):
            attr_ref = value["attr"]
            var_name = attr_ref.get("var")
            path = attr_ref.get("path")
            if not isinstance(var_name, str) or not var_name.strip():
                raise DSLValidationError("attr.var must be a non-empty string")
            try:
                parse_attr_path(path)
            except ValueError as exc:
                raise DSLValidationError(str(exc)) from exc
            refs.add(var_name)
            return refs
        for nested in value.values():
            refs.update(_read_var_refs(nested))
        return refs
    return refs


def _validate_predicate(predicate: Any, defined_vars: set[str]) -> set[str]:
    if not isinstance(predicate, dict):
        raise DSLValidationError("condition.predicate must be an object")
    _require_fields(predicate, {"op"}, step_type="predicate")
    op = str(predicate.get("op", "")).strip()
    if op not in ALLOWED_OPERATORS:
        allowed = ", ".join(sorted(ALLOWED_OPERATORS))
        raise DSLValidationError(f"predicate.op must be one of: {allowed}")

    if op == "exists":
        if "value" not in predicate:
            raise DSLValidationError("exists predicate must include `value`")
        refs = _read_var_refs(predicate["value"])
    else:
        if "left" not in predicate or "right" not in predicate:
            raise DSLValidationError("predicate must include both `left` and `right` for non-exists operators")
        refs = _read_var_refs(predicate["left"]) | _read_var_refs(predicate["right"])

    _ensure_defined(refs, defined_vars, context="predicate")
    return refs


def _ensure_defined(var_refs: set[str], defined_vars: set[str], *, context: str) -> None:
    missing = sorted(var_refs - defined_vars)
    if missing:
        missing_str = ", ".join(missing)
        raise DSLValidationError(f"undefined variable reference(s) in {context}: {missing_str}")


@dataclass(frozen=True)
class ValidationSummary:
    """Validation output with declared symbols."""

    declared_variables: set[str]


def _validate_step_list(
    steps: Sequence[PlanStep],
    *,
    defined_vars: set[str],
    assigned_vars: set[str],
) -> set[str]:
    branch_defined = set(defined_vars)

    for step in steps:
        payload = step.payload
        step_type = step.step_type
        if step_type not in STEP_TYPES:
            allowed = ", ".join(sorted(STEP_TYPES))
            raise DSLValidationError(f"step.type must be one of: {allowed}")

        if step_type == "retrieve":
            _require_fields(payload, {"type", "artifact_id", "output"}, step_type=step_type)
            output = str(payload["output"]).strip()
            if not output:
                raise DSLValidationError("retrieve.output must be a non-empty string")
            if output in assigned_vars:
                raise DSLValidationError(f"variable already assigned in this scope: {output}")
            assigned_vars.add(output)
            branch_defined.add(output)
            continue

        if step_type == "q-llm":
            _require_fields(
                payload,
                {"type", "inputs", "prompt", "output_schema", "output", "intent", "output_semantics"},
                step_type=step_type,
            )
            refs = _read_var_refs(payload.get("inputs"))
            _ensure_defined(refs, branch_defined, context="q-llm.inputs")
            if not isinstance(payload.get("output_schema"), dict):
                raise DSLValidationError("q-llm.output_schema must be an object")
            if not str(payload.get("intent", "")).strip():
                raise DSLValidationError("q-llm.intent must be a non-empty string")
            if not str(payload.get("output_semantics", "")).strip():
                raise DSLValidationError("q-llm.output_semantics must be a non-empty string")
            output = str(payload["output"]).strip()
            if not output:
                raise DSLValidationError("q-llm.output must be a non-empty string")
            if output in assigned_vars:
                raise DSLValidationError(f"variable already assigned in this scope: {output}")
            assigned_vars.add(output)
            branch_defined.add(output)
            continue

        if step_type == "tool":
            _require_fields(
                payload,
                {"type", "tool_name", "inputs", "output", "intent", "output_semantics"},
                step_type=step_type,
            )
            refs = _read_var_refs(payload.get("inputs"))
            _ensure_defined(refs, branch_defined, context="tool.inputs")
            if not str(payload.get("tool_name", "")).strip():
                raise DSLValidationError("tool.tool_name must be a non-empty string")
            if not str(payload.get("intent", "")).strip():
                raise DSLValidationError("tool.intent must be a non-empty string")
            if not str(payload.get("output_semantics", "")).strip():
                raise DSLValidationError("tool.output_semantics must be a non-empty string")
            output = str(payload["output"]).strip()
            if not output:
                raise DSLValidationError("tool.output must be a non-empty string")
            if output in assigned_vars:
                raise DSLValidationError(f"variable already assigned in this scope: {output}")
            assigned_vars.add(output)
            branch_defined.add(output)
            continue

        if step_type == "display":
            _require_fields(payload, {"type", "items"}, step_type=step_type)
            items = payload.get("items")
            if not isinstance(items, list):
                raise DSLValidationError("display.items must be a list")
            refs = _read_var_refs(items)
            _ensure_defined(refs, branch_defined, context="display.items")
            continue

        if step_type == "condition":
            _require_fields(payload, {"type", "predicate"}, step_type=step_type)
            _validate_predicate(payload["predicate"], branch_defined)
            _validate_step_list(step.true_branch, defined_vars=set(branch_defined), assigned_vars=set(assigned_vars))
            _validate_step_list(step.false_branch, defined_vars=set(branch_defined), assigned_vars=set(assigned_vars))
            continue

        _require_fields(payload, {"type", "collection", "item_var"}, step_type=step_type)
        item_var = str(payload.get("item_var", "")).strip()
        refs = _read_var_refs(payload.get("collection"))
        _ensure_defined(refs, branch_defined, context="loop.collection")
        if not item_var:
            raise DSLValidationError("loop.item_var must be a non-empty string")
        if item_var in branch_defined:
            raise DSLValidationError(f"loop.item_var must not shadow an enclosing variable: {item_var}")
        inner_defined = set(branch_defined)
        inner_defined.add(item_var)
        _validate_step_list(step.body, defined_vars=inner_defined, assigned_vars=assigned_vars | {item_var})

    return branch_defined


def validate_plan(plan: DSLPlan) -> ValidationSummary:
    """Validate plan shape and variable scoping constraints."""
    declared = _validate_step_list(plan.steps, defined_vars=set(), assigned_vars=set())
    return ValidationSummary(declared_variables=declared)
