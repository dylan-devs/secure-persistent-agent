from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol

from dsl.executor import ExecutionResult, PlanExecutor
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

    def execute(self, steps: list[dict[str, Any]]) -> ExecutionResult:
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

        for variable_name, value in result.variables.items():
            self.persistence.put(
                artifact_id=variable_name,
                value=value,
                metadata={"source": "execution_variable"},
            )
        return result
