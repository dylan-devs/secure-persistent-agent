from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from dsl.executor import ExecutionResult, PlanExecutor
from dsl.parser import parse_plan
from dsl.qllm import QuarantineLLM
from dsl.references import ReferenceStore
from dsl.registry import ToolRegistry
from dsl.types import QLLMConfig

from agent.persistence import InMemoryPersistence

ToolCallable = Callable[..., Any]


class SupportsStructuredGenerate(Protocol):
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any: ...


@dataclass
class _FailingQLLMClient:
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any:
        raise RuntimeError("q-llm step encountered but no qllm_client was configured")


@dataclass
class AgentExecutor:
    """Concrete-plan executor backed by existing DSL primitives."""

    tools: dict[str, ToolCallable]
    persistence: InMemoryPersistence
    qllm_client: SupportsStructuredGenerate | None = None
    tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)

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
                        persisted_by_output[output] = (artifact_id, {
                            "source": f"{step_type}_output",
                            "step_id": step_id,
                            "output_var": output,
                            "intent": str(step.get("intent", "")).strip(),
                            "output_semantics": str(step.get("output_semantics", "")).strip(),
                            "schema": schema,
                            "reference": artifact_id,
                        })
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
        parse_plan({"steps": steps})
        registry = ToolRegistry(tools=self.tools)
        references = ReferenceStore.from_dict(self.persistence.to_reference_payload())
        qllm = QuarantineLLM(
            client=self.qllm_client or _FailingQLLMClient(),
            config=QLLMConfig(provider="agent", model="agent", enforce_output_schema=True),
        )
        executor = PlanExecutor(
            registry=registry,
            references=references,
            qllm=qllm,
        )
        result = executor.execute(steps)
        persistable_outputs = self._collect_persistable_outputs(steps)
        for variable_name, (artifact_id, metadata) in persistable_outputs.items():
            if variable_name not in result.variables:
                continue
            self.persistence.put(
                artifact_id=artifact_id,
                value=result.variables[variable_name],
                metadata=metadata,
            )
        return result
