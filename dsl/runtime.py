from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .config import load_runtime_config
from .errors import IFCVerificationError
from .executor import PlanExecutor
from .ifc.lattice import Lattice
from .ifc.policies import ToolPolicyStore
from .ifc.verifier import DualLattice, verify_plan_ifc
from .parser import parse_plan
from .qllm import QuarantineLLM, SupportsQuarantineGenerate
from .references import ReferenceStore
from .registry import ToolRegistry
from .types import DSLPlan, DSLRuntimeResult, IFCResult, PlanStep, SecurityLabel
from .validator import validate_plan


@dataclass
class DSLRuntime:
    """Top-level orchestration entrypoint."""

    qllm_client: SupportsQuarantineGenerate

    def _rewrite_tool_names(
        self, plan: DSLPlan, tool_mapping_registry: dict[str, dict[str, Any]]
    ) -> DSLPlan:
        """Return a new DSLPlan with abstract tool names replaced by their concrete counterparts."""
        return DSLPlan(steps=[self._rewrite_step(s, tool_mapping_registry) for s in plan.steps])

    def _rewrite_step(
        self, step: PlanStep, tool_mapping_registry: dict[str, dict[str, Any]]
    ) -> PlanStep:
        if step.step_type == "tool":
            abstract_name = str(step.payload.get("tool_name", "")).strip()
            mapping = tool_mapping_registry.get(abstract_name, {})
            concrete_name = str(mapping.get("concrete_tool", abstract_name)).strip()
            new_payload = {**step.payload, "tool_name": concrete_name} if concrete_name else step.payload
            return PlanStep(step_type=step.step_type, payload=new_payload)
        if step.step_type == "condition":
            return PlanStep(
                step_type=step.step_type,
                payload=step.payload,
                true_branch=tuple(self._rewrite_step(s, tool_mapping_registry) for s in step.true_branch),
                false_branch=tuple(self._rewrite_step(s, tool_mapping_registry) for s in step.false_branch),
            )
        if step.step_type == "loop":
            return PlanStep(
                step_type=step.step_type,
                payload=step.payload,
                body=tuple(self._rewrite_step(s, tool_mapping_registry) for s in step.body),
            )
        return step

    def run(
        self,
        *,
        config: dict[str, Any],
        plan: dict[str, Any],
        query_label: SecurityLabel,
        tool_registry_override: dict[str, Callable[..., Any]] | None = None,
    ) -> DSLRuntimeResult:
        runtime_cfg = load_runtime_config(config)
        parsed_plan = parse_plan(plan)
        validate_plan(parsed_plan)
        ifc_plan = parsed_plan
        if runtime_cfg.planning_mode == "abstract":
            ifc_plan = self._rewrite_tool_names(parsed_plan, runtime_cfg.tool_mapping_registry)

        lattice = DualLattice(
            confidentiality=Lattice.from_order(runtime_cfg.confidentiality_order),
            integrity=Lattice.from_order(runtime_cfg.integrity_order),
        )
        policies = ToolPolicyStore(policies=runtime_cfg.tool_policies)
        references = ReferenceStore(artifacts=runtime_cfg.references)
        initial_labels = {artifact_id: artifact.label for artifact_id, artifact in runtime_cfg.references.items()}

        ifc = verify_plan_ifc(
            ifc_plan,
            lattice=lattice,
            policies=policies,
            initial_labels=initial_labels,
            query_label=query_label,
        )
        if not ifc.passed:
            first_violation = ifc.violations[0]
            raise IFCVerificationError(
                (
                    f"IFC verification failed at step "
                    f"'{first_violation.step_id or first_violation.step_index}': "
                    f"{first_violation.rule} ({first_violation.detail})"
                ),
                violations=ifc.violations,
            )

        registry = (
            ToolRegistry(tools=tool_registry_override)
            if tool_registry_override is not None
            else ToolRegistry.from_import_paths(runtime_cfg.tool_registry)
        )
        executor = PlanExecutor(
            registry=registry,
            references=references,
            qllm=QuarantineLLM(client=self.qllm_client, config=runtime_cfg.qllm),
            concrete_tool_input_schemas=runtime_cfg.concrete_tool_input_schemas,
            concrete_tool_output_schemas=runtime_cfg.concrete_tool_output_schemas,
            abstract_tool_input_schemas=runtime_cfg.abstract_tool_input_schemas,
            abstract_tool_output_schemas=runtime_cfg.abstract_tool_output_schemas,
            planning_mode=runtime_cfg.planning_mode,
            tool_mapping_registry=runtime_cfg.tool_mapping_registry,
        )
        execution = executor.execute(parsed_plan)
        return DSLRuntimeResult(
            status="executed",
            ifc=IFCResult(passed=True, labels=ifc.labels, violations=[]),
            outputs={
                "display": execution.display_outputs,
                "variables": execution.variables,
                "persisted_artifacts": execution.persisted_artifacts,
            },
            trace=execution.trace,
        )
