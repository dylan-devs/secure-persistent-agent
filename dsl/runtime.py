from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .config import load_runtime_config
from .executor import PlanExecutor
from .ifc.lattice import Poset
from .ifc.policies import ToolPolicyStore
from .ifc.verifier import DualLattice, verify_plan_ifc
from .plan.parser import parse_plan
from .qllm import QuarantineLLM, SupportsQuarantineGenerate
from .references import ReferenceStore
from .registry import ToolRegistry
from .types import DSLRuntimeResult, IFCResult, SecurityLabel
from .plan.validator import validate_plan


@dataclass
class DSLRuntime:
    """Top-level orchestration entrypoint."""

    qllm_client: SupportsQuarantineGenerate

    def _rewrite_tool_names(
        self, steps: list[dict[str, Any]], tool_mapping_registry: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        rewritten: list[dict[str, Any]] = []
        for step in steps:
            step_copy = dict(step)
            step_type = str(step_copy.get("type", "")).strip()
            if step_type == "tool":
                abstract_name = str(step_copy.get("tool_name", "")).strip()
                mapping = tool_mapping_registry.get(abstract_name, {})
                concrete_name = str(mapping.get("concrete_tool", abstract_name)).strip()
                if concrete_name:
                    step_copy["tool_name"] = concrete_name
            elif step_type == "condition":
                true_branch = step_copy.get("true_branch", [])
                false_branch = step_copy.get("false_branch", [])
                if isinstance(true_branch, list):
                    step_copy["true_branch"] = self._rewrite_tool_names(true_branch, tool_mapping_registry)
                if isinstance(false_branch, list):
                    step_copy["false_branch"] = self._rewrite_tool_names(false_branch, tool_mapping_registry)
            elif step_type == "loop":
                body = step_copy.get("body", [])
                if isinstance(body, list):
                    step_copy["body"] = self._rewrite_tool_names(body, tool_mapping_registry)
            rewritten.append(step_copy)
        return rewritten

    def run(
        self,
        *,
        config: dict[str, Any],
        plan: dict[str, Any],
        query_label: dict[str, str],
        tool_registry_override: dict[str, Callable[..., Any]] | None = None,
    ) -> DSLRuntimeResult:
        runtime_cfg = load_runtime_config(config)
        parsed_plan = parse_plan(plan)
        validate_plan(parsed_plan)
        ifc_plan = parsed_plan
        if runtime_cfg.planning_mode == "abstract":
            rewritten = {"steps": self._rewrite_tool_names(parsed_plan.to_dict()["steps"], runtime_cfg.tool_mapping_registry)}
            ifc_plan = parse_plan(rewritten)

        lattice = DualLattice(
            confidentiality=Poset.from_order(runtime_cfg.confidentiality_order),
            integrity=Poset.from_order(runtime_cfg.integrity_order),
        )
        policies = ToolPolicyStore(policies=runtime_cfg.tool_policies)
        references = ReferenceStore(artifacts=runtime_cfg.references)
        initial_labels = {artifact_id: artifact.label for artifact_id, artifact in runtime_cfg.references.items()}

        q_label = SecurityLabel(
            confidentiality=str(query_label["confidentiality"]).strip(),
            integrity=str(query_label["integrity"]).strip(),
        )
        ifc = verify_plan_ifc(
            ifc_plan,
            lattice=lattice,
            policies=policies,
            initial_labels=initial_labels,
            query_label=q_label,
        )
        if not ifc.passed:
            return DSLRuntimeResult(
                status="ifc_failed",
                ifc=ifc,
                outputs={},
                trace=[],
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
        execution = executor.execute(parsed_plan.to_dict()["steps"])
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
