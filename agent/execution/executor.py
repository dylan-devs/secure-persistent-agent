from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from dsl.errors import IFCVerificationError
from dsl.executor import ExecutionResult
from dsl.runtime import DSLRuntime

from agent.persistence import InMemoryPersistence

from .models import _FailingQLLMClient
from .protocols import SupportsStructuredGenerate, ToolCallable


@dataclass
class AgentExecutor:
    """Concrete-plan executor backed by existing DSL primitives."""

    tools: dict[str, ToolCallable]
    persistence: InMemoryPersistence
    qllm_client: SupportsStructuredGenerate | None = None
    tool_output_schemas: dict[str, dict[str, Any]] | None = None
    ifc_lattice: dict[str, dict[str, Any]] | None = None
    ifc_tool_policies: dict[str, dict[str, dict[str, str]]] | None = None
    ifc_query_label: dict[str, str] | None = None

    def __post_init__(self) -> None:
        self.tool_output_schemas = dict(self.tool_output_schemas or {})
        self.ifc_lattice = copy.deepcopy(self.ifc_lattice or self._default_ifc_lattice())
        self.ifc_tool_policies = copy.deepcopy(self.ifc_tool_policies or self._default_ifc_tool_policies())
        self.ifc_query_label = dict(self.ifc_query_label or {"confidentiality": "public", "integrity": "trusted"})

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
            "quarantine_llm": {"provider": "agent", "model": "agent", "enforce_output_schema": True},
            "references": self.persistence.to_reference_payload(),
        }

    def _collect_persistable_outputs(self, steps: list[dict[str, Any]]) -> dict[str, tuple[str, dict[str, Any]]]:
        persisted_by_output: dict[str, tuple[str, dict[str, Any]]] = {}

        def walk(step_list: list[dict[str, Any]]) -> None:
            for step in step_list:
                step_type = str(step.get("type", "")).strip()
                if step_type in {"tool", "q-llm"}:
                    output = str(step.get("output", "")).strip()
                    step_id = str(step.get("step_id", "")).strip()
                    if output:
                        artifact_id = f"{output}:{step_id or 'unknown'}"
                        schema: dict[str, Any] = {}
                        if step_type == "q-llm":
                            raw_schema = step.get("output_schema")
                            if isinstance(raw_schema, dict):
                                schema = copy.deepcopy(raw_schema)
                        else:
                            tool_name = str(step.get("tool_name", "")).strip()
                            raw_schema = self.tool_output_schemas.get(tool_name) if tool_name else None
                            if isinstance(raw_schema, dict):
                                schema = copy.deepcopy(raw_schema)
                        persisted_by_output[output] = (
                            artifact_id,
                            {
                                "source": f"{step_type}_output",
                                "step_id": step_id,
                                "output_var": output,
                                "intent": str(step.get("intent", "")).strip(),
                                "output_semantics": str(step.get("output_semantics", "")).strip(),
                                "schema": schema,
                                "reference": artifact_id,
                            },
                        )
                    continue

                if step_type == "condition":
                    true_branch = step.get("true_branch", [])
                    false_branch = step.get("false_branch", [])
                    if isinstance(true_branch, list):
                        walk(true_branch)
                    if isinstance(false_branch, list):
                        walk(false_branch)
                    continue

                if step_type == "loop":
                    body = step.get("body", [])
                    if isinstance(body, list):
                        walk(body)

        walk(steps)
        return persisted_by_output

    def execute(self, steps: list[dict[str, Any]]) -> ExecutionResult:
        runtime = DSLRuntime(qllm_client=self.qllm_client or _FailingQLLMClient())
        runtime_result = runtime.run(
            config=self._build_dsl_runtime_config(),
            plan={"steps": steps},
            query_label=self.ifc_query_label,
            tool_registry_override=self.tools,
        )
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
        persistable_outputs = self._collect_persistable_outputs(steps)
        for variable_name, (artifact_id, metadata) in persistable_outputs.items():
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

