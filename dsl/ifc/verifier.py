from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from dsl.attr_path import parse_attr_path
from dsl.errors import IFCViolation, IFCVerificationError
from dsl.ifc.lattice import Lattice
from dsl.ifc.policies import ToolPolicyStore
from dsl.types import DSLPlan, IFCResult, PlanStep, SecurityLabel

REDACTED_LITERAL = "[REDACTED]"


def _resolve_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, str):
        return refs
    if isinstance(value, list):
        for item in value:
            refs.update(_resolve_refs(item))
        return refs
    if isinstance(value, dict):
        if set(value.keys()) == {"var"} and isinstance(value["var"], str):
            refs.add(value["var"])
            return refs
        if set(value.keys()) == {"attr"} and isinstance(value["attr"], dict):
            var_name = value["attr"].get("var")
            path = value["attr"].get("path")
            if not isinstance(var_name, str) or not var_name.strip():
                raise IFCVerificationError("attr.var must be a non-empty string")
            try:
                parse_attr_path(path)
            except ValueError as exc:
                raise IFCVerificationError(str(exc)) from exc
            refs.add(var_name)
            return refs
        for nested in value.values():
            refs.update(_resolve_refs(nested))
        return refs
    return refs


@dataclass(frozen=True)
class DualLattice:
    confidentiality: Lattice
    integrity: Lattice

    def label_join(self, left: SecurityLabel, right: SecurityLabel) -> SecurityLabel:
        return SecurityLabel(
            confidentiality=self.confidentiality.join(left.confidentiality, right.confidentiality),
            integrity=self.integrity.meet(left.integrity, right.integrity),
        )


def _input_effective_label(
    refs: set[str],
    labels: dict[str, SecurityLabel],
    pc: SecurityLabel,
    lattice: DualLattice,
) -> SecurityLabel:
    effective = pc
    for ref in refs:
        if ref not in labels:
            raise IFCVerificationError(f"unknown label for variable '{ref}'")
        effective = lattice.label_join(effective, labels[ref])
    return effective


def _eval_predicate_ref_labels(
    predicate: dict[str, Any],
    labels: dict[str, SecurityLabel],
    pc: SecurityLabel,
    lattice: DualLattice,
) -> SecurityLabel:
    op = str(predicate.get("op", "")).strip()
    if op == "exists":
        refs = _resolve_refs(predicate.get("value"))
    else:
        refs = _resolve_refs(predicate.get("left")) | _resolve_refs(predicate.get("right"))
    return _input_effective_label(refs, labels, pc, lattice)


def _check_input_policy(
    *,
    effective: SecurityLabel,
    policy_input: SecurityLabel,
    lattice: DualLattice,
) -> tuple[bool, bool]:
    conf_ok = lattice.confidentiality.leq(effective.confidentiality, policy_input.confidentiality)
    int_ok = lattice.integrity.leq(policy_input.integrity, effective.integrity)
    return conf_ok, int_ok


def _redaction_reason(
    *,
    conf_ok: bool,
    int_ok: bool,
    effective: SecurityLabel,
    policy_input: SecurityLabel,
) -> str:
    reasons: list[str] = []
    if not conf_ok:
        reasons.append(
            f"effective C={effective.confidentiality} exceeds display C={policy_input.confidentiality}"
        )
    if not int_ok:
        reasons.append(f"effective I={effective.integrity} below display I={policy_input.integrity}")
    return "; ".join(reasons)


def _rewrite_display_value(
    value: Any,
    *,
    labels: dict[str, SecurityLabel],
    pc: SecurityLabel,
    lattice: DualLattice,
    display_policy: SecurityLabel,
    step_index: int,
    step_id: str | None,
    step_path: tuple[int, ...],
    item_path: tuple[int | str, ...],
    redactions: list[dict[str, Any]],
) -> tuple[Any, int]:
    if isinstance(value, list):
        rewritten_items: list[Any] = []
        count = 0
        for idx, item in enumerate(value):
            rewritten, nested_count = _rewrite_display_value(
                item,
                labels=labels,
                pc=pc,
                lattice=lattice,
                display_policy=display_policy,
                step_index=step_index,
                step_id=step_id,
                step_path=step_path,
                item_path=(*item_path, idx),
                redactions=redactions,
            )
            rewritten_items.append(rewritten)
            count += nested_count
        return rewritten_items, count

    if isinstance(value, dict):
        if (set(value.keys()) == {"var"} and isinstance(value["var"], str)) or (
            set(value.keys()) == {"attr"} and isinstance(value["attr"], dict)
        ):
            refs = _resolve_refs(value)
            effective = _input_effective_label(refs, labels, pc, lattice)
            conf_ok, int_ok = _check_input_policy(
                effective=effective,
                policy_input=display_policy,
                lattice=lattice,
            )
            if conf_ok and int_ok:
                return value, 0

            redactions.append(
                {
                    "step_index": step_index,
                    "step_id": step_id,
                    "step_path": list(step_path),
                    "item_path": list(item_path),
                    "ref": deepcopy(value),
                    "reason": _redaction_reason(
                        conf_ok=conf_ok,
                        int_ok=int_ok,
                        effective=effective,
                        policy_input=display_policy,
                    ),
                    "effective_label": {
                        "confidentiality": effective.confidentiality,
                        "integrity": effective.integrity,
                    },
                    "display_policy": {
                        "confidentiality": display_policy.confidentiality,
                        "integrity": display_policy.integrity,
                    },
                }
            )
            return REDACTED_LITERAL, 1

        rewritten_obj: dict[str, Any] = {}
        count = 0
        for key, nested in value.items():
            rewritten, nested_count = _rewrite_display_value(
                nested,
                labels=labels,
                pc=pc,
                lattice=lattice,
                display_policy=display_policy,
                step_index=step_index,
                step_id=step_id,
                step_path=step_path,
                item_path=(*item_path, key),
                redactions=redactions,
            )
            rewritten_obj[key] = rewritten
            count += nested_count
        return rewritten_obj, count

    # Literal/non-reference display values are still control-flow dependent.
    # Check the current pc label against display policy to block implicit leaks.
    conf_ok, int_ok = _check_input_policy(
        effective=pc,
        policy_input=display_policy,
        lattice=lattice,
    )
    if conf_ok and int_ok:
        return value, 0

    redactions.append(
        {
            "step_index": step_index,
            "step_id": step_id,
            "step_path": list(step_path),
            "item_path": list(item_path),
            "ref": deepcopy(value),
            "reason": _redaction_reason(
                conf_ok=conf_ok,
                int_ok=int_ok,
                effective=pc,
                policy_input=display_policy,
            ),
            "effective_label": {
                "confidentiality": pc.confidentiality,
                "integrity": pc.integrity,
            },
            "display_policy": {
                "confidentiality": display_policy.confidentiality,
                "integrity": display_policy.integrity,
            },
        }
    )
    return REDACTED_LITERAL, 1


def verify_plan_ifc(
    plan: DSLPlan,
    *,
    lattice: DualLattice,
    policies: ToolPolicyStore,
    initial_labels: dict[str, SecurityLabel],
    query_label: SecurityLabel,
    display_policy: SecurityLabel,
) -> IFCResult:
    """Statically verify IFC rules for a plan."""
    labels = dict(initial_labels)
    step_output_labels: dict[str, SecurityLabel] = {}
    violations: list[IFCViolation] = []
    display_redactions: list[dict[str, Any]] = []

    def walk_steps(
        steps: Sequence[PlanStep],
        pc: SecurityLabel,
        labels: dict[str, SecurityLabel],
        *,
        path_prefix: tuple[int, ...],
    ) -> tuple[bool, tuple[PlanStep, ...]]:
        rewritten_steps: list[PlanStep] = []
        for index, step in enumerate(steps):
            payload = step.payload
            step_type = step.step_type
            step_id = str(payload.get("step_id", "")).strip() or None
            step_path = (*path_prefix, index)

            if step_type == "retrieve":
                output = str(payload["output"])
                source_var = str(payload["artifact_id"])
                if source_var not in labels:
                    violations.append(
                        IFCViolation(
                            step_index=index,
                            step_id=step_id,
                            step_type=step_type,
                            rule="unknown_reference_label",
                            detail=f"no label found for artifact '{source_var}'",
                        )
                    )
                    return False, tuple(rewritten_steps)
                labels[output] = lattice.label_join(labels[source_var], pc)
                rewritten_steps.append(step)
                continue

            if step_type == "display":
                rewritten_items, redacted_count = _rewrite_display_value(
                    payload.get("items", []),
                    labels=labels,
                    pc=pc,
                    lattice=lattice,
                    display_policy=display_policy,
                    step_index=index,
                    step_id=step_id,
                    step_path=step_path,
                    item_path=(),
                    redactions=display_redactions,
                )
                rewritten_payload = dict(payload)
                rewritten_payload["items"] = rewritten_items
                if redacted_count > 0:
                    rewritten_payload["ifc_redactions"] = {
                        "count": redacted_count,
                        "literal": REDACTED_LITERAL,
                    }
                rewritten_steps.append(PlanStep(step_type=step_type, payload=rewritten_payload))
                continue

            if step_type == "condition":
                predicate_label = _eval_predicate_ref_labels(payload["predicate"], labels, pc, lattice)
                nested_pc = lattice.label_join(pc, predicate_label)
                true_ok, rewritten_true = walk_steps(
                    step.true_branch, nested_pc, dict(labels), path_prefix=step_path
                )
                if not true_ok:
                    return False, tuple(rewritten_steps)
                false_ok, rewritten_false = walk_steps(
                    step.false_branch, nested_pc, dict(labels), path_prefix=step_path
                )
                if not false_ok:
                    return False, tuple(rewritten_steps)
                rewritten_steps.append(
                    PlanStep(
                        step_type=step_type,
                        payload=payload,
                        true_branch=rewritten_true,
                        false_branch=rewritten_false,
                    )
                )
                continue

            if step_type == "loop":
                collection_refs = _resolve_refs(payload["collection"])
                loop_pc = _input_effective_label(collection_refs, labels, pc, lattice)
                item_var = str(payload.get("item_var", "")).strip()
                body_labels = dict(labels)
                if item_var:
                    body_labels[item_var] = loop_pc
                body_ok, rewritten_body = walk_steps(
                    step.body, loop_pc, body_labels, path_prefix=step_path
                )
                if not body_ok:
                    return False, tuple(rewritten_steps)
                rewritten_steps.append(
                    PlanStep(
                        step_type=step_type,
                        payload=payload,
                        body=rewritten_body,
                    )
                )
                continue

            refs = _resolve_refs(payload.get("inputs"))
            effective = _input_effective_label(refs, labels, pc, lattice)
            output = str(payload["output"]).strip()

            if step_type == "q-llm":
                # q-llm is treated as a conservative transform with pc/influence only.
                labels[output] = effective
                if step_id:
                    step_output_labels[step_id] = labels[output]
                rewritten_steps.append(step)
                continue

            tool_name = str(payload["tool_name"]).strip()
            policy = policies.get(tool_name)
            conf_ok, int_ok = _check_input_policy(
                effective=effective,
                policy_input=policy.input_label,
                lattice=lattice,
            )
            if not conf_ok:
                violations.append(
                    IFCViolation(
                        step_index=index,
                        step_id=step_id,
                        step_type=step_type,
                        rule="confidentiality_input_violation",
                        detail=(
                            f"effective C={effective.confidentiality} exceeds tool input C={policy.input_label.confidentiality} "
                            f"for tool '{tool_name}'"
                        ),
                    )
                )
                return False, tuple(rewritten_steps)

            if not int_ok:
                violations.append(
                    IFCViolation(
                        step_index=index,
                        step_id=step_id,
                        step_type=step_type,
                        rule="integrity_input_violation",
                        detail=(
                            f"effective I={effective.integrity} below required I={policy.input_label.integrity} "
                            f"for tool '{tool_name}'"
                        ),
                    )
                )
                return False, tuple(rewritten_steps)

            labels[output] = SecurityLabel(
                confidentiality=lattice.confidentiality.join(
                    effective.confidentiality,
                    policy.output_label.confidentiality,
                ),
                integrity=lattice.integrity.meet(
                    effective.integrity,
                    policy.output_label.integrity,
                ),
            )
            if step_id:
                step_output_labels[step_id] = labels[output]
            rewritten_steps.append(step)

        return True, tuple(rewritten_steps)

    passed, rewritten_steps = walk_steps(plan.steps, query_label, labels, path_prefix=())
    return IFCResult(
        passed=passed,
        labels=labels,
        violations=violations,
        rewritten_plan=DSLPlan(steps=list(rewritten_steps)),
        display_redactions=display_redactions,
        step_output_labels=step_output_labels,
    )
