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
from .registry import PolicyDispatchRunner, ToolRegistry
from .types import DSLPlan, DSLRuntimeResult, IFCResult, PlanStep, SecurityLabel
from .validator import validate_plan


@dataclass
class DSLRuntime:
    """Top-level orchestration entrypoint."""

    qllm_client: SupportsQuarantineGenerate

    def _apply_display_rewrite_step(self, original: PlanStep, rewritten: PlanStep) -> PlanStep:
        if original.step_type != rewritten.step_type:
            return original
        if original.step_type == "display":
            merged_payload = dict(original.payload)
            if "items" in rewritten.payload:
                merged_payload["items"] = rewritten.payload["items"]
            if "ifc_redactions" in rewritten.payload:
                merged_payload["ifc_redactions"] = rewritten.payload["ifc_redactions"]
            return PlanStep(step_type=original.step_type, payload=merged_payload)
        if original.step_type == "condition":
            if len(original.true_branch) != len(rewritten.true_branch):
                return original
            if len(original.false_branch) != len(rewritten.false_branch):
                return original
            true_branch = tuple(self._apply_display_rewrite_step(o, r) for o, r in zip(original.true_branch, rewritten.true_branch))
            false_branch = tuple(self._apply_display_rewrite_step(o, r) for o, r in zip(original.false_branch, rewritten.false_branch))
            return PlanStep(
                step_type=original.step_type,
                payload=original.payload,
                true_branch=true_branch,
                false_branch=false_branch,
            )
        if original.step_type == "loop":
            if len(original.body) != len(rewritten.body):
                return original
            body = tuple(self._apply_display_rewrite_step(o, r) for o, r in zip(original.body, rewritten.body))
            return PlanStep(step_type=original.step_type, payload=original.payload, body=body)
        return original

    def _merge_display_rewrites(self, original: DSLPlan, rewritten: DSLPlan) -> DSLPlan:
        if len(original.steps) != len(rewritten.steps):
            return original
        merged_steps = [self._apply_display_rewrite_step(o, r) for o, r in zip(original.steps, rewritten.steps)]
        return DSLPlan(steps=merged_steps)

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
            display_policy=runtime_cfg.display_policy,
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

        if tool_registry_override is not None:
            registry = ToolRegistry(
                tools=tool_registry_override,
                runner=PolicyDispatchRunner(
                    tools=tool_registry_override,
                    policies=runtime_cfg.tool_execution_policies,
                    docker_import_registry=runtime_cfg.tool_registry,
                ),
            )
        else:
            imported_registry = ToolRegistry.from_import_paths(runtime_cfg.tool_registry)
            registry = ToolRegistry(
                tools=imported_registry.tools,
                runner=PolicyDispatchRunner(
                    tools=imported_registry.tools,
                    policies=runtime_cfg.tool_execution_policies,
                    docker_import_registry=runtime_cfg.tool_registry,
                ),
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
        execution_plan = parsed_plan
        if ifc.rewritten_plan is not None:
            if runtime_cfg.planning_mode == "abstract":
                execution_plan = self._merge_display_rewrites(parsed_plan, ifc.rewritten_plan)
            else:
                execution_plan = ifc.rewritten_plan
        execution = executor.execute(execution_plan)
        ifc_trace = [{"type": "ifc_display_redaction", **event} for event in ifc.display_redactions]
        return DSLRuntimeResult(
            status="executed",
            ifc=IFCResult(
                passed=True,
                labels=ifc.labels,
                violations=[],
                display_redactions=ifc.display_redactions,
                step_output_labels=ifc.step_output_labels,
            ),
            outputs={
                "display": execution.display_outputs,
                "variables": execution.variables,
                "persisted_artifacts": execution.persisted_artifacts,
                "ifc_display_redactions": ifc.display_redactions,
            },
            trace=ifc_trace + execution.trace,
        )
