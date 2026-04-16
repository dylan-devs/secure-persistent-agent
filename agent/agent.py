from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.generators import SupportsGenerate, SupportsStructuredGenerate
from agent.planner import ConcretePlanner, DSLPlan
from dsl.errors import IFCVerificationError
from dsl.types import DSLRuntimeResult

from .execution import AgentExecutor
from .persistence import InMemoryPersistence
from .utils import load_ifc_config

@dataclass
class Agent:
    """Minimal concrete-only planning agent with execution and persistence."""

    model: SupportsGenerate
    concrete_tools: ConcreteToolSet
    tool_implementations: dict[str, Any]
    persistence: InMemoryPersistence = field(default_factory=InMemoryPersistence)
    qllm_client: SupportsStructuredGenerate | None = None
    ifc_config_path: str | None = None
    use_default_ifc_config: bool = True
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
        ifc_cfg = load_ifc_config(
            ifc_config_path=self.ifc_config_path,
            use_default_ifc_config=self.use_default_ifc_config,
        )
        ifc_lattice = ifc_cfg.get("lattice")
        if ifc_lattice is not None and not isinstance(ifc_lattice, dict):
            raise ValueError("ifc config 'lattice' must be an object")
        ifc_tool_policies = ifc_cfg.get("tool_policies")
        if ifc_tool_policies is not None and not isinstance(ifc_tool_policies, dict):
            raise ValueError("ifc config 'tool_policies' must be an object")
        ifc_query_label = ifc_cfg.get("query_label")
        if ifc_query_label is not None and not isinstance(ifc_query_label, dict):
            raise ValueError("ifc config 'query_label' must be an object")
        self._executor = AgentExecutor(
            tools=self.tool_implementations,
            persistence=self.persistence,
            qllm_client=self.qllm_client,
            tool_output_schemas=tool_output_schemas,
            ifc_lattice=ifc_lattice,
            ifc_tool_policies=ifc_tool_policies,
            ifc_query_label=ifc_query_label,
        )

    def plan(self, query: str, **kwargs: Any) -> DSLPlan:
        return self._planner.generate(
            query=query,
            concrete_tools=self.concrete_tools,
            persisted_artifacts=self.persistence.artifacts_for_planner(),
            **kwargs,
        )

    def run(self, query: str, *, raise_on_ifc_failure: bool = True, **kwargs: Any) -> dict[str, Any]:
        plan = self.plan(query, **kwargs)
        try:
            execution = self._executor.execute(plan.steps)
        except IFCVerificationError as exc:
            if raise_on_ifc_failure:
                raise
            violations: list[dict[str, Any]] = []
            rt = self._executor.last_runtime_result
            if rt is not None:
                violations = [asdict(v) for v in rt.ifc.violations]
            return {
                "plan": plan.to_dict(),
                "display": [],
                "variables": {},
                "trace": [],
                "status": "ifc_failed",
                "error": str(exc),
                "ifc_violations": violations,
            }
        return {
            "plan": plan.to_dict(),
            "display": execution.display_outputs,
            "variables": execution.variables,
            "trace": execution.trace,
        }

    @property
    def last_runtime_result(self) -> DSLRuntimeResult | None:
        return self._executor.last_runtime_result
