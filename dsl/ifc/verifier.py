from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dsl.attr_path import parse_attr_path
from dsl.errors import IFCViolation, IFCVerificationError
from dsl.ifc.lattice import Poset
from dsl.ifc.policies import ToolPolicyStore
from dsl.types import DSLPlan, IFCResult, SecurityLabel


def _resolve_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, str):
        if value.startswith("$"):
            refs.add(value[1:])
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
    confidentiality: Poset
    integrity: Poset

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


def verify_plan_ifc(
    plan: DSLPlan,
    *,
    lattice: DualLattice,
    policies: ToolPolicyStore,
    initial_labels: dict[str, SecurityLabel],
    query_label: SecurityLabel,
) -> IFCResult:
    """Statically verify IFC rules for a plan."""
    labels = dict(initial_labels)
    violations: list[IFCViolation] = []

    def walk_steps(steps: list[dict[str, Any]], pc: SecurityLabel) -> bool:
        nonlocal labels

        for index, step in enumerate(steps):
            step_type = str(step.get("type", "")).strip()
            step_id = str(step.get("step_id", "")).strip() or None

            if step_type == "retrieve":
                output = str(step["output"])
                source_var = str(step["artifact_id"])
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
                    return False
                labels[output] = lattice.label_join(labels[source_var], pc)
                continue

            if step_type == "display":
                continue

            if step_type == "condition":
                predicate_label = _eval_predicate_ref_labels(step["predicate"], labels, pc, lattice)
                nested_pc = lattice.label_join(pc, predicate_label)
                if not walk_steps(step["true_branch"], nested_pc):
                    return False
                if not walk_steps(step["false_branch"], nested_pc):
                    return False
                continue

            if step_type == "loop":
                collection_refs = _resolve_refs(step["collection"])
                loop_pc = _input_effective_label(collection_refs, labels, pc, lattice)
                item_var = str(step.get("item_var", "")).strip()
                had_item_var = item_var in labels
                previous_item_label = labels.get(item_var)
                if item_var:
                    labels[item_var] = loop_pc
                if not walk_steps(step["body"], loop_pc):
                    return False
                if item_var:
                    if had_item_var and previous_item_label is not None:
                        labels[item_var] = previous_item_label
                    else:
                        labels.pop(item_var, None)
                continue

            refs = _resolve_refs(step.get("inputs"))
            effective = _input_effective_label(refs, labels, pc, lattice)
            output = str(step["output"]).strip()

            if step_type == "q-llm":
                # q-llm is treated as a conservative transform with pc/influence only.
                labels[output] = effective
                continue

            tool_name = str(step["tool_name"]).strip()
            policy = policies.get(tool_name)

            if not lattice.confidentiality.leq(effective.confidentiality, policy.input_label.confidentiality):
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
                return False

            if not lattice.integrity.leq(policy.input_label.integrity, effective.integrity):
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
                return False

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

        return True

    passed = walk_steps([s.payload for s in plan.steps], query_label)
    return IFCResult(passed=passed, labels=labels, violations=violations)
