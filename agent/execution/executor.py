from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from dsl.errors import IFCVerificationError
from dsl.executor import ExecutionResult
from dsl.runtime import DSLRuntime
from dsl.types import DSLRuntimeResult

from agent.generators import SupportsStructuredGenerate
from agent.persistence import InMemoryPersistence

from .models import _FailingStructuredGenerator
from .protocols import ToolCallable


@dataclass
class AgentExecutor:
    """Concrete-plan executor backed by existing DSL primitives."""

    tools: dict[str, ToolCallable]
    persistence: InMemoryPersistence
    qllm_client: SupportsStructuredGenerate | None = None
    tool_input_schemas: dict[str, dict[str, Any]] | None = None
    tool_output_schemas: dict[str, dict[str, Any]] | None = None
    abstract_tool_input_schemas: dict[str, dict[str, Any]] | None = None
    abstract_tool_output_schemas: dict[str, dict[str, Any]] | None = None
    ifc_lattice: dict[str, dict[str, Any]] | None = None
    ifc_tool_policies: dict[str, dict[str, dict[str, str]]] | None = None
    ifc_query_label: dict[str, str] | None = None
    planning_mode: str = "concrete"
    tool_mapping_registry: dict[str, dict[str, Any]] | None = None
    last_runtime_result: DSLRuntimeResult | None = None

    def __post_init__(self) -> None:
        self.tool_input_schemas = dict(self.tool_input_schemas or {})
        self.tool_output_schemas = dict(self.tool_output_schemas or {})
        self.abstract_tool_input_schemas = dict(self.abstract_tool_input_schemas or {})
        self.abstract_tool_output_schemas = dict(self.abstract_tool_output_schemas or {})
        self.ifc_lattice = copy.deepcopy(self.ifc_lattice or self._default_ifc_lattice())
        self.ifc_tool_policies = copy.deepcopy(self.ifc_tool_policies or self._default_ifc_tool_policies())
        self.ifc_query_label = dict(self.ifc_query_label or {"confidentiality": "public", "integrity": "trusted"})
        self.planning_mode = str(self.planning_mode or "concrete").strip().lower()
        self.tool_mapping_registry = copy.deepcopy(self.tool_mapping_registry or {})

    def _default_ifc_lattice(self) -> dict[str, dict[str, Any]]:
        return {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        }

    def _default_ifc_tool_policies(self) -> dict[str, dict[str, dict[str, str]]]:
        return {
            tool_name: {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            }
            for tool_name in self.tools
        }

    def _build_dsl_runtime_config(self) -> dict[str, Any]:
        # Keep the agent/dsl boundary explicit by constructing the same config
        # shape consumed by DSLRuntime.
        return {
            "lattice": self.ifc_lattice,
            "tool_policies": self.ifc_tool_policies,
            "tool_registry": {name: "agent.tools:placeholder" for name in self.tools},
            "concrete_tool_input_schemas": self.tool_input_schemas,
            "concrete_tool_output_schemas": self.tool_output_schemas,
            # Backwards-compatible alias while DSL config contracts transition.
            "tool_output_schemas": self.tool_output_schemas,
            "abstract_tool_input_schemas": self.abstract_tool_input_schemas,
            "abstract_tool_output_schemas": self.abstract_tool_output_schemas,
            "quarantine_llm": {"provider": "agent", "model": "agent", "enforce_output_schema": True},
            "references": self.persistence.to_reference_payload(),
            "planning_mode": self.planning_mode,
            "tool_mapping_registry": self.tool_mapping_registry,
        }

    def execute(self, steps: list[dict[str, Any]]) -> ExecutionResult:
        runtime = DSLRuntime(qllm_client=self.qllm_client or _FailingStructuredGenerator())
        runtime_result = runtime.run(
            config=self._build_dsl_runtime_config(),
            plan={"steps": steps},
            query_label=self.ifc_query_label,
            tool_registry_override=self.tools,
        )
        self.last_runtime_result = runtime_result
        if runtime_result.status != "executed":
            first_violation = runtime_result.ifc.violations[0]
            raise IFCVerificationError(
                f"IFC verification failed at step '{first_violation.step_id or first_violation.step_index}': "
                f"{first_violation.rule} ({first_violation.detail})"
            )
        result = ExecutionResult(
            variables=dict(runtime_result.outputs.get("variables", {})),
            display_outputs=list(runtime_result.outputs.get("display", [])),
            trace=list(runtime_result.trace),
        )
        persisted_artifacts = runtime_result.outputs.get("persisted_artifacts", [])
        if not isinstance(persisted_artifacts, list):
            persisted_artifacts = []
        for item in persisted_artifacts:
            if not isinstance(item, dict):
                continue
            variable_name = str(item.get("output_var", "")).strip()
            artifact_id = str(item.get("artifact_id", "")).strip()
            metadata = item.get("metadata", {})
            if not variable_name or not artifact_id or not isinstance(metadata, dict):
                continue
            if variable_name not in result.variables:
                continue
            runtime_label = runtime_result.ifc.labels.get(variable_name)
            label_payload = {"confidentiality": "public", "integrity": "trusted"}
            if runtime_label is not None:
                label_payload = {
                    "confidentiality": runtime_label.confidentiality,
                    "integrity": runtime_label.integrity,
                }
            self.persistence.put(
                artifact_id=artifact_id,
                value=result.variables[variable_name],
                label=label_payload,
                metadata=metadata,
            )
        return result

