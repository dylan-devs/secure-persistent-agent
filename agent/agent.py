from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.models import SupportsGenerate
from agent.planner import ConcretePlanner, DSLPlan

from .execution import AgentExecutor, SupportsStructuredGenerate
from .persistence import InMemoryPersistence

@dataclass
class Agent:
    """Minimal concrete-only planning agent with execution and persistence."""

    model: SupportsGenerate
    concrete_tools: ConcreteToolSet
    tool_implementations: dict[str, Any]
    persistence: InMemoryPersistence = field(default_factory=InMemoryPersistence)
    qllm_client: SupportsStructuredGenerate | None = None
    mode: str = "concrete_only"

    def __post_init__(self) -> None:
        if self.mode != "concrete_only":
            raise ValueError("only concrete_only mode is currently supported")
        available = {tool.name for tool in self.concrete_tools.tools}
        implemented = set(self.tool_implementations.keys())
        missing = sorted(available - implemented)
        if missing:
            missing_str = ", ".join(missing)
            raise ValueError(f"missing tool implementations for concrete tools: {missing_str}")

        self._planner = ConcretePlanner(model=self.model)
        tool_output_schemas = {tool.name: tool.output_schema.to_dict() for tool in self.concrete_tools.tools}
        self._executor = AgentExecutor(
            tools=self.tool_implementations,
            persistence=self.persistence,
            qllm_client=self.qllm_client,
            tool_output_schemas=tool_output_schemas,
        )

    def plan(self, query: str, **kwargs: Any) -> DSLPlan:
        return self._planner.generate(
            query=query,
            concrete_tools=self.concrete_tools,
            persisted_artifacts=self.persistence.artifacts_for_planner(),
            **kwargs,
        )

    def run(self, query: str, **kwargs: Any) -> dict[str, Any]:
        plan = self.plan(query, **kwargs)
        execution = self._executor.execute(plan.steps)
        return {
            "plan": plan.to_dict(),
            "display": execution.display_outputs,
            "variables": execution.variables,
            "trace": execution.trace,
        }
