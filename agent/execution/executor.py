from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from agent.abstract_concrete_mapping.models import ToolMappingSet
from agent.abstract_tools import ToolSet
from dsl.executor import ExecutionResult
from dsl.ifc.policies import ToolPolicyStore
from dsl.runtime import DSLRuntime
from dsl.types import DSLPlan, DSLRuntimeResult, SecurityLabel, ToolExecutionConfig

from agent.generators import SupportsStructuredGenerate
from agent.persistence import InMemoryPersistence

from .models import _FailingStructuredGenerator
from .protocols import ToolCallable


@dataclass
class AgentExecutor:
    """Runs DSL plan steps against the real tool implementations.

    Wraps DSLRuntime to provide the agent layer with a clean execution interface:
    builds runtime config, dispatches execution, and persists
    output artifacts back into the agent's persistence store.
    """

    tools: dict[str, ToolCallable]
    persistence: InMemoryPersistence
    tool_import_registry: dict[str, str] = field(default_factory=dict)
    qllm_client: SupportsStructuredGenerate | None = None
    concrete_tools: ToolSet | None = None
    abstract_tools: ToolSet | None = None
    ifc_lattice: dict[str, dict[str, Any]] | None = None
    ifc_tool_policies: ToolPolicyStore | None = None
    ifc_query_label: SecurityLabel | None = None
    ifc_display_policy: SecurityLabel | None = None
    tool_execution_policies: dict[str, ToolExecutionConfig] | None = None
    planning_mode: str = "concrete"
    tool_mapping_registry: dict[str, dict[str, Any]] | None = None
    last_runtime_result: DSLRuntimeResult | None = None
    last_persisted_artifact_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.concrete_tools = self.concrete_tools if self.concrete_tools is not None else ToolSet(tools=[])
        self.abstract_tools = self.abstract_tools if self.abstract_tools is not None else ToolSet(tools=[])
        self.ifc_lattice = copy.deepcopy(self.ifc_lattice or self._default_ifc_lattice())
        self.ifc_tool_policies = copy.deepcopy(self.ifc_tool_policies or self._default_ifc_tool_policies())
        self.ifc_query_label = self.ifc_query_label or SecurityLabel(
            confidentiality="public",
            integrity="trusted",
        )
        # Default display sink policy follows query label only when explicit
        # display policy is omitted. Explicit config remains independent.
        self.ifc_display_policy = self.ifc_display_policy or SecurityLabel(
            confidentiality=self.ifc_query_label.confidentiality,
            integrity=self.ifc_query_label.integrity,
        )
        self.tool_execution_policies = copy.deepcopy(self.tool_execution_policies or {})
        self.planning_mode = str(self.planning_mode or "concrete").strip().lower()
        self.tool_mapping_registry = copy.deepcopy(self.tool_mapping_registry or {})
        self.tool_import_registry = {
            str(k): str(v) for k, v in dict(self.tool_import_registry or {}).items()
        }

    # ------------------------------------------------------------------
    # IFC defaults (single-label permissive lattice)
    # ------------------------------------------------------------------

    def _default_ifc_lattice(self) -> dict[str, dict[str, Any]]:
        return {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        }

    def _default_ifc_tool_policies(self) -> ToolPolicyStore:
        if not self.tools:
            return ToolPolicyStore(policies={})
        return ToolPolicyStore.from_dict(
            {
                tool_name: {
                    "input": {"confidentiality": "public", "integrity": "trusted"},
                    "output": {"confidentiality": "public", "integrity": "trusted"},
                }
                for tool_name in self.tools
            }
        )

    # ------------------------------------------------------------------
    # DSL config construction
    # ------------------------------------------------------------------

    def _build_dsl_runtime_config(
        self,
        *,
        abstract_tools: ToolSet | None = None,
        tool_mapping: ToolMappingSet | None = None,
    ) -> dict[str, Any]:
        """Build the config dict consumed by DSLRuntime.

        ``abstract_tools`` and ``tool_mapping_registry`` can be supplied per-call
        to override the instance defaults (used in abstract planning mode).
        Tool callables are passed separately via tool_registry_override so the
        host can keep in-process callables while Docker uses real import paths
        from tool_registry (or tool_import_registry).
        """
        effective_abstract_tools = abstract_tools if abstract_tools is not None else self.abstract_tools
        effective_mapping_registry = (
            tool_mapping.as_runtime_registry()
            if tool_mapping is not None
            else dict(self.tool_mapping_registry or {})
        )
        import_registry = dict(self.tool_import_registry) if self.tool_import_registry else {
            name: "agent.tools:placeholder" for name in self.tools
        }
        return {
            "tool_policies": self._runtime_tool_policies_payload(),
            "lattice": self.ifc_lattice,
            "display_policy": {
                "confidentiality": self.ifc_display_policy.confidentiality,
                "integrity": self.ifc_display_policy.integrity,
            },
            "tool_registry": import_registry,
            "concrete_tool_input_schemas": self.concrete_tools.to_input_schemas(),
            "concrete_tool_output_schemas": self.concrete_tools.to_output_schemas(),
            "abstract_tool_input_schemas": effective_abstract_tools.to_input_schemas(),
            "abstract_tool_output_schemas": effective_abstract_tools.to_output_schemas(),
            "quarantine_llm": {"provider": "agent", "model": "agent", "enforce_output_schema": True},
            "references": self.persistence.to_reference_payload(),
            "planning_mode": self.planning_mode,
            "tool_mapping_registry": effective_mapping_registry,
        }

    def _runtime_tool_policies_payload(self) -> dict[str, dict[str, Any]]:
        payload = self.ifc_tool_policies.to_dict()
        for tool_name, execution in self.tool_execution_policies.items():
            if tool_name not in payload:
                continue
            payload[tool_name]["execution"] = {
                "mode": execution.mode,
                "image": execution.image,
                "timeout_sec": execution.timeout_sec,
                "network": execution.network,
            }
        return payload

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def execute(
        self,
        plan: DSLPlan,
        *,
        abstract_tools: ToolSet | None = None,
        tool_mapping: ToolMappingSet | None = None,
        source_query_id: str | None = None,
    ) -> ExecutionResult:
        runtime = DSLRuntime(qllm_client=self.qllm_client or _FailingStructuredGenerator())
        runtime_result = runtime.run(
            config=self._build_dsl_runtime_config(
                abstract_tools=abstract_tools,
                tool_mapping=tool_mapping,
            ),
            plan=plan.to_dict(),
            query_label=self.ifc_query_label,
            tool_registry_override=self.tools,
        )
        self.last_runtime_result = runtime_result

        result = ExecutionResult(
            variables=dict(runtime_result.outputs.get("variables", {})),
            display_outputs=list(runtime_result.outputs.get("display", [])),
            trace=list(runtime_result.trace),
        )
        self.last_persisted_artifact_ids = self._persist_artifacts(
            result,
            runtime_result,
            source_query_id=source_query_id,
        )
        return result

    def _persist_artifacts(
        self,
        result: ExecutionResult,
        runtime_result: DSLRuntimeResult,
        *,
        source_query_id: str | None = None,
    ) -> list[str]:
        """Write tool and q-llm output artifacts from this execution into persistence."""
        persisted_artifact_ids: list[str] = []
        persisted_artifacts = runtime_result.outputs.get("persisted_artifacts", [])
        if not isinstance(persisted_artifacts, list):
            return persisted_artifact_ids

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

            label = self._label_for_variable(variable_name, runtime_result)
            if label is None:
                continue

            stamped_metadata = dict(metadata)
            if source_query_id:
                stamped_metadata["source_query_id"] = source_query_id

            self.persistence.put(
                artifact_id=artifact_id,
                value=result.variables[variable_name],
                label=label,
                metadata=stamped_metadata,
            )
            persisted_artifact_ids.append(artifact_id)

        return persisted_artifact_ids

    def _label_for_variable(
        self,
        variable_name: str,
        runtime_result: DSLRuntimeResult,
    ) -> SecurityLabel | None:
        """Return the IFC label for a variable, if no label return None"""
        runtime_label = runtime_result.ifc.labels.get(variable_name)
        return runtime_label
