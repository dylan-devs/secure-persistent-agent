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
            parsed_plan,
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
            tool_output_schemas=runtime_cfg.tool_output_schemas,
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
