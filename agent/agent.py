from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable

# Phases emitted to optional `Agent.on_progress(phase, payload)` for CLI / telemetry.
AGENT_PROGRESS_CONCRETE_PLAN = "concrete_plan"
AGENT_PROGRESS_ABSTRACT_TOOLS = "abstract_tools"
AGENT_PROGRESS_TOOL_MAPPINGS = "tool_mappings"
AGENT_PROGRESS_DSL_PLAN = "dsl_plan"
AGENT_PROGRESS_EXECUTION_START = "execution_start"
AGENT_PROGRESS_EXECUTION_DONE = "execution_done"
AGENT_PROGRESS_EXECUTION_IFC_BLOCKED = "execution_ifc_blocked"

from agent.abstract_concrete_mapping import ToolMapper, ToolMappingSet
from agent.abstract_tools import AbstractToolGenerator, ToolSet
from agent.generators import SupportsEmbed, SupportsGenerate, SupportsStructuredGenerate
from agent.planner import DSLPlan, DSLPlanner
from dsl.errors import IFCVerificationError
from dsl.types import DSLRuntimeResult

from .execution import AgentExecutor
from .persistence import InMemoryPersistence
from .utils import load_ifc_config

@dataclass
class Agent:
    """Planning agent supporting concrete and abstract planning modes."""

    model: SupportsGenerate
    concrete_tools: ToolSet
    tool_implementations: dict[str, Any]
    persistence: InMemoryPersistence = field(default_factory=InMemoryPersistence)
    qllm_client: SupportsStructuredGenerate | None = None
    embedding_model: SupportsEmbed | None = None
    ifc_config_path: str | None = None
    mode: str = "concrete_only"
    mapping_similarity_threshold: float = 0.5
    mapping_max_candidates_per_abstract: int = 4
    last_tool_mappings: ToolMappingSet | None = None
    last_abstract_tools: ToolSet | None = None
    last_abstract_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    last_abstract_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    on_progress: Callable[[str, dict[str, Any]], None] | None = None

    def __post_init__(self) -> None:
        if self.mode not in {"concrete_only", "abstract"}:
            raise ValueError("mode must be one of: concrete_only, abstract")
        if self.mode == "abstract" and self.embedding_model is None:
            raise ValueError("embedding_model is required when mode='abstract'")
        available = {tool.name for tool in self.concrete_tools.tools}
        implemented = set(self.tool_implementations.keys())
        missing = sorted(available - implemented)
        if missing:
            missing_str = ", ".join(missing)
            raise ValueError(f"missing tool implementations for concrete tools: {missing_str}")

        embedding_model = self.embedding_model
        if self.mode == "abstract" and embedding_model is None:
            raise ValueError("embedding_model is required when mode='abstract'")

        self._planner = DSLPlanner(model=self.model)
        self._abstract_tool_generator = AbstractToolGenerator(model=self.model)
        self._tool_mapper = ToolMapper(
            model=self.model,
            embedding_model=embedding_model,
            similarity_threshold=self.mapping_similarity_threshold,
            max_candidates_per_abstract=self.mapping_max_candidates_per_abstract,
        )
        tool_input_schemas = {tool.name: tool.input_schema.to_dict() for tool in self.concrete_tools.tools}
        tool_output_schemas = {tool.name: tool.output_schema.to_dict() for tool in self.concrete_tools.tools}
        ifc_cfg = load_ifc_config(
            ifc_config_path=self.ifc_config_path,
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
            tool_input_schemas=tool_input_schemas,
            tool_output_schemas=tool_output_schemas,
            ifc_lattice=ifc_lattice,
            ifc_tool_policies=ifc_tool_policies,
            ifc_query_label=ifc_query_label,
            planning_mode="concrete" if self.mode == "concrete_only" else "abstract",
        )

    def plan(self, query: str, **kwargs: Any) -> DSLPlan:
        if self.mode == "concrete_only":
            dsl_plan = self._planner.generate(
                query=query,
                tools=self.concrete_tools,
                persisted_artifacts=self.persistence.artifacts_for_planner(),
                **kwargs,
            )
            if self.on_progress:
                self.on_progress(AGENT_PROGRESS_CONCRETE_PLAN, {"plan": dsl_plan.to_dict()})
            return dsl_plan
        abstract_tools = self._abstract_tool_generator.generate(query, **kwargs)
        self.last_abstract_input_schemas = {
            tool.name: tool.input_schema.to_dict() for tool in abstract_tools.tools
        }
        self.last_abstract_output_schemas = {
            tool.name: tool.output_schema.to_dict() for tool in abstract_tools.tools
        }
        if self.on_progress:
            self.on_progress(AGENT_PROGRESS_ABSTRACT_TOOLS, {"abstract_tools": abstract_tools.to_dict()})
        mappings = self._tool_mapper.generate(
            query=query,
            abstract_tools=abstract_tools,
            concrete_tools=self.concrete_tools,
            plan=None,
            **kwargs,
        )
        self.last_abstract_tools = abstract_tools
        self.last_tool_mappings = mappings
        if self.on_progress:
            self.on_progress(AGENT_PROGRESS_TOOL_MAPPINGS, {"tool_mappings": mappings.to_dict()})
        dsl_plan = self._planner.generate(
            query=query,
            tools=abstract_tools,
            persisted_artifacts=self.persistence.artifacts_for_planner(),
            **kwargs,
        )
        if self.on_progress:
            self.on_progress(AGENT_PROGRESS_DSL_PLAN, {"plan": dsl_plan.to_dict()})
        return dsl_plan

    def run(self, query: str, *, raise_on_ifc_failure: bool = True, **kwargs: Any) -> dict[str, Any]:
        plan = self.plan(query, **kwargs)
        if self.mode == "abstract":
            self._executor.tool_mapping_registry = (
                self.last_tool_mappings.as_runtime_registry() if self.last_tool_mappings else {}
            )
            self._executor.abstract_tool_input_schemas = dict(self.last_abstract_input_schemas)
            self._executor.abstract_tool_output_schemas = dict(self.last_abstract_output_schemas)
        if self.on_progress:
            self.on_progress(
                AGENT_PROGRESS_EXECUTION_START,
                {"step_count": len(plan.steps)},
            )
        try:
            execution = self._executor.execute(plan.steps)
        except IFCVerificationError as exc:
            if self.on_progress:
                self.on_progress(
                    AGENT_PROGRESS_EXECUTION_IFC_BLOCKED,
                    {"error": str(exc)},
                )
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
                "planning_mode": "concrete" if self.mode == "concrete_only" else "abstract",
                "error": str(exc),
                "ifc_violations": violations,
                "abstract_tools": self.last_abstract_tools.to_dict() if self.last_abstract_tools else {},
                "tool_mappings": self.last_tool_mappings.to_dict() if self.last_tool_mappings else {},
            }
        if self.on_progress:
            self.on_progress(
                AGENT_PROGRESS_EXECUTION_DONE,
                {
                    "trace_steps": len(execution.trace),
                    "display_batches": len(execution.display_outputs),
                },
            )
        return {
            "plan": plan.to_dict(),
            "display": execution.display_outputs,
            "variables": execution.variables,
            "trace": execution.trace,
            "planning_mode": "concrete" if self.mode == "concrete_only" else "abstract",
            "abstract_tools": self.last_abstract_tools.to_dict() if self.last_abstract_tools else {},
            "tool_mappings": self.last_tool_mappings.to_dict() if self.last_tool_mappings else {},
        }

    @property
    def last_runtime_result(self) -> DSLRuntimeResult | None:
        return self._executor.last_runtime_result
