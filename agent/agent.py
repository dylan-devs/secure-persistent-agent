from __future__ import annotations

import traceback
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from agent.abstract_concrete_mapping import ToolMapper, ToolMappingSet
from agent.abstract_tools import AbstractToolGenerator, ToolSet
from agent.errors import AgentError, AgentToolMappingError
from agent.generators import SupportsEmbed, SupportsGenerate, SupportsStructuredGenerate
from agent.planner import DSLPlan, DSLPlanner
from dsl.errors import (
    DSLConfigError,
    DSLExecutionError,
    DSLRuntimeError,
    DSLValidationError,
    IFCVerificationError,
    QLLMExecutionError,
    SchemaValidationError,
    ToolExecutionError,
    ToolMappingError,
)
from dsl.ifc.policies import ToolPolicyStore
from dsl.types import DEFAULT_DOCKER_TOOL_IMAGE, DSLRuntimeResult, SecurityLabel, ToolExecutionConfig
from dsl.tools import collect_tool_step_names

from dsl.executor import ExecutionResult

from .execution import AgentExecutor
from .persistence import InMemoryPersistence
from .loading import load_ifc_config

# Progress phase constants emitted to Agent.on_progress for CLI and telemetry.
AGENT_PROGRESS_ARTIFACT_STORE = "artifact_store"
AGENT_PROGRESS_CONCRETE_PLAN = "concrete_plan"
AGENT_PROGRESS_ABSTRACT_TOOLS = "abstract_tools"
AGENT_PROGRESS_TOOL_MAPPINGS = "tool_mappings"
AGENT_PROGRESS_DSL_PLAN = "dsl_plan"
AGENT_PROGRESS_EXECUTION_START = "execution_start"
AGENT_PROGRESS_EXECUTION_DONE = "execution_done"
AGENT_PROGRESS_EXECUTION_ERROR = "execution_error"


@dataclass(frozen=True)
class AgentResult:
    """The typed result of Agent.run().

    ``status`` is ``"executed"`` on success, otherwise a typed failure status
    (e.g. ``"ifc_failed"``, ``"validation_failed"``, ``"execution_failed"``,
    ``"config_failed"``, ``"qllm_failed"``). Check ``result.succeeded`` as a convenience.
    """

    plan: DSLPlan
    display: list[Any]
    variables: dict[str, Any]
    trace: list[Any]
    planning_mode: str
    status: str
    abstract_tools: ToolSet
    tool_mappings: ToolMappingSet | None
    error: str | None = None
    error_type: str | None = None
    error_details: dict[str, Any] = field(default_factory=dict)
    ifc_violations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def succeeded(self) -> bool:
        return self.status == "executed"

    @property
    def failure_kind(self) -> str | None:
        if self.status == "executed":
            return None
        return self.status


@dataclass
class Agent:
    """Planning agent supporting concrete and abstract planning modes.

    In ``concrete`` mode the planner is given the real tool set directly.
    In ``abstract`` mode the agent first synthesises abstract tool schemas,
    maps them to concrete tools via embeddings + LLM, and then plans against
    the abstract tools so the DSL runtime can apply the mapping at execution time.
    """

    model: SupportsGenerate
    concrete_tools: ToolSet
    tool_implementations: dict[str, Any]
    tool_import_registry: dict[str, str] = field(default_factory=dict)

    persistence: InMemoryPersistence = field(default_factory=InMemoryPersistence)
    qllm_client: SupportsStructuredGenerate | None = None
    embedding_model: SupportsEmbed | None = None
    ifc_config_path: str | None = None
    mode: str = "concrete"
    mapping_similarity_threshold: float = 0.6
    mapping_max_candidates_per_abstract: int = 3
    planner_sees_artifact_values: bool = False
    on_progress: Callable[[str, dict[str, Any]], None] | None = None

    # Populated during abstract planning; exposed so callers can inspect results.
    abstract_tools: ToolSet = field(default_factory=lambda: ToolSet(tools=[]))
    tool_mappings: ToolMappingSet | None = None
    _latest_plan: DSLPlan | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._validate_mode()
        self._validate_tool_coverage()
        (
            ifc_lattice,
            ifc_tool_policies,
            tool_execution_policies,
            ifc_query_label,
            ifc_display_policy,
        ) = self._load_ifc_components()
        self._planner = DSLPlanner(model=self.model)
        self._abstract_tool_generator = AbstractToolGenerator(model=self.model)
        self._tool_mapper = ToolMapper(
            model=self.model,
            embedding_model=self.embedding_model,  # type: ignore[arg-type]
            similarity_threshold=self.mapping_similarity_threshold,
            max_candidates_per_abstract=self.mapping_max_candidates_per_abstract,
        )
        self._executor = AgentExecutor(
            tools=self.tool_implementations,
            tool_import_registry=self.tool_import_registry,
            persistence=self.persistence,
            qllm_client=self.qllm_client,
            concrete_tools=self.concrete_tools,
            abstract_tools=self.abstract_tools,
            ifc_lattice=ifc_lattice,
            ifc_tool_policies=ifc_tool_policies,
            tool_execution_policies=tool_execution_policies,
            ifc_query_label=ifc_query_label,
            ifc_display_policy=ifc_display_policy,
            planning_mode=self.mode,
        )

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def _validate_mode(self) -> None:
        if self.mode not in {"concrete", "abstract"}:
            raise ValueError("mode must be one of: concrete, abstract")
        if self.mode == "abstract" and self.embedding_model is None:
            raise ValueError("embedding_model is required when mode='abstract'")

    def _validate_tool_coverage(self) -> None:
        available = {tool.name for tool in self.concrete_tools.tools}
        implemented = set(self.tool_implementations.keys())
        missing = sorted(available - implemented)
        if missing:
            raise ValueError(
                f"missing tool implementations for concrete tools: {', '.join(missing)}"
            )
        
    def _parse_tool_policies(self, tool_policies: dict | None) -> ToolPolicyStore | None:
        if tool_policies is None:
            return None
        if not isinstance(tool_policies, dict):
            raise ValueError("ifc config 'tool_policies' must be an object")
        return ToolPolicyStore.from_dict(tool_policies)

    def _parse_tool_execution_policies(
        self,
        tool_policies: dict | None,
    ) -> dict[str, ToolExecutionConfig]:
        if tool_policies is None:
            return {}
        if not isinstance(tool_policies, dict):
            raise ValueError("ifc config 'tool_policies' must be an object")
        parsed: dict[str, ToolExecutionConfig] = {}
        for raw_name, raw_policy in tool_policies.items():
            if not isinstance(raw_policy, dict):
                raise ValueError(f"ifc config tool policy '{raw_name}' must be an object")
            tool_name = str(raw_name).strip()
            execution = raw_policy.get("execution")
            if execution is None:
                parsed[tool_name] = ToolExecutionConfig(mode="in_process")
                continue
            if not isinstance(execution, dict):
                raise ValueError(f"ifc config tool policy '{tool_name}'.execution must be an object")
            mode = str(execution.get("mode", "in_process")).strip().lower() or "in_process"
            if mode not in {"in_process", "docker"}:
                raise ValueError(
                    f"ifc config tool policy '{tool_name}'.execution.mode must be one of: in_process, docker"
                )
            timeout_raw = execution.get("timeout_sec", 30)
            if isinstance(timeout_raw, bool):
                raise ValueError(
                    f"ifc config tool policy '{tool_name}'.execution.timeout_sec must be a positive integer"
                )
            try:
                timeout_sec = int(timeout_raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"ifc config tool policy '{tool_name}'.execution.timeout_sec must be a positive integer"
                ) from exc
            if timeout_sec <= 0:
                raise ValueError(
                    f"ifc config tool policy '{tool_name}'.execution.timeout_sec must be a positive integer"
                )
            network = str(execution.get("network", "none")).strip() or "none"
            image_raw = execution.get("image")
            image = str(image_raw).strip() if image_raw is not None else None
            if mode == "docker" and not image:
                image = DEFAULT_DOCKER_TOOL_IMAGE
            parsed[tool_name] = ToolExecutionConfig(
                mode=mode,
                image=image,
                timeout_sec=timeout_sec,
                network=network,
            )
        return parsed


    def _parse_query_label(self, query_label: dict | None) -> SecurityLabel | None:
        if query_label is None:
            return None
        if not isinstance(query_label, dict):
            raise ValueError("ifc config 'query_label' must be an object")
        confidentiality = str(query_label.get("confidentiality", "")).strip()
        integrity = str(query_label.get("integrity", "")).strip()
        if not confidentiality or not integrity:
            raise ValueError("ifc config 'query_label' must include confidentiality and integrity")
        return SecurityLabel(confidentiality=confidentiality, integrity=integrity)

    def _parse_display_policy(self, display_policy: dict | None) -> SecurityLabel | None:
        if display_policy is None:
            return None
        if not isinstance(display_policy, dict):
            raise ValueError("ifc config 'display_policy' must be an object")
        confidentiality = str(display_policy.get("confidentiality", "")).strip()
        integrity = str(display_policy.get("integrity", "")).strip()
        if not confidentiality or not integrity:
            raise ValueError("ifc config 'display_policy' must include confidentiality and integrity")
        return SecurityLabel(confidentiality=confidentiality, integrity=integrity)


    def _load_ifc_components(
        self,
    ) -> tuple[
        dict[str, Any] | None,
        ToolPolicyStore | None,
        dict[str, ToolExecutionConfig],
        SecurityLabel | None,
        SecurityLabel | None,
    ]:
        """Load and validate the optional IFC config file.

        Returns (lattice, tool_policies, query_label, display_policy), each of which
        may be None when not specified (the executor will apply its own defaults).
        """
        cfg = load_ifc_config(ifc_config_path=self.ifc_config_path)

        lattice = cfg.get("lattice")
        if lattice is not None and not isinstance(lattice, dict):
            raise ValueError("ifc config 'lattice' must be an object")

        tool_policies = cfg.get("tool_policies")
        parsed_tool_policies = self._parse_tool_policies(tool_policies)
        parsed_tool_execution_policies = self._parse_tool_execution_policies(tool_policies)

        query_label = cfg.get("query_label")
        parsed_query_label = self._parse_query_label(query_label)
        display_policy = cfg.get("display_policy")
        parsed_display_policy = self._parse_display_policy(display_policy)

        return (
            lattice,
            parsed_tool_policies,
            parsed_tool_execution_policies,
            parsed_query_label,
            parsed_display_policy,
        )

    # ------------------------------------------------------------------
    # Progress helper
    # ------------------------------------------------------------------

    def _emit(self, phase: str, payload: dict[str, Any]) -> None:
        if self.on_progress:
            self.on_progress(phase, payload)

    # ------------------------------------------------------------------
    # Planning
    # ------------------------------------------------------------------

    def _artifacts_for_planner(self) -> list[dict[str, Any]]:
        return self.persistence.artifacts_for_planner(
            include_values=self.planner_sees_artifact_values
        )

    def _plan_concrete(
        self,
        query: str,
        *,
        planner_context: str | None = None,
        **llm_kwargs: Any,
    ) -> DSLPlan:
        plan = self._planner.generate(
            query=query,
            tools=self.concrete_tools,
            persisted_artifacts=self._artifacts_for_planner(),
            prior_queries=self.persistence.queries_for_planner(),
            planner_context=planner_context,
            include_artifact_values=self.planner_sees_artifact_values,
            **llm_kwargs,
        )
        self._latest_plan = plan
        self._emit(AGENT_PROGRESS_CONCRETE_PLAN, {"plan": plan.to_dict()})
        return plan

    def _plan_abstract(
        self,
        query: str,
        *,
        planner_context: str | None = None,
        abstract_context: str | None = None,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> DSLPlan:
        self.abstract_tools = self._abstract_tool_generator.generate(
            query, abstract_context=abstract_context, **llm_kwargs
        )
        self._emit(AGENT_PROGRESS_ABSTRACT_TOOLS, {"abstract_tools": self.abstract_tools.to_dict()})

        plan = self._planner.generate(
            query=query,
            tools=self.abstract_tools,
            persisted_artifacts=self._artifacts_for_planner(),
            prior_queries=self.persistence.queries_for_planner(),
            planner_context=planner_context,
            include_artifact_values=self.planner_sees_artifact_values,
            **llm_kwargs,
        )
        self._latest_plan = plan
        self._emit(AGENT_PROGRESS_DSL_PLAN, {"plan": plan.to_dict()})

        planned_tool_names = collect_tool_step_names(plan)
        self.tool_mappings = self._tool_mapper.generate(
            abstract_tools=self.abstract_tools,
            concrete_tools=self.concrete_tools,
            abstract_tool_names=planned_tool_names,
            mapper_context=mapper_context,
            **llm_kwargs,
        )
        self._emit(AGENT_PROGRESS_TOOL_MAPPINGS, {"tool_mappings": self.tool_mappings.to_dict()})
        return plan

    def plan(
        self,
        query: str,
        *,
        planner_context: str | None = None,
        abstract_context: str | None = None,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> DSLPlan:
        if self.mode == "abstract":
            return self._plan_abstract(
                query,
                planner_context=planner_context,
                abstract_context=abstract_context,
                mapper_context=mapper_context,
                **llm_kwargs,
            )
        return self._plan_concrete(query, planner_context=planner_context, **llm_kwargs)

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(
        self,
        query: str,
        *,
        raise_on_dsl_error: bool = False,
        planner_context: str | None = None,
        abstract_context: str | None = None,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> AgentResult:
        query_id = self.persistence.begin_query(query)
        artifact_ids: list[str] = []
        self._emit(
            AGENT_PROGRESS_ARTIFACT_STORE,
            {
                "artifacts": self._artifacts_for_planner(),
                "prior_queries": self.persistence.queries_for_planner(),
            },
        )
        self._latest_plan = None
        try:
            plan = self.plan(
                query,
                planner_context=planner_context,
                abstract_context=abstract_context,
                mapper_context=mapper_context,
                **llm_kwargs,
            )

            self._emit(AGENT_PROGRESS_EXECUTION_START, {"step_count": len(plan.steps)})

            execute_kwargs: dict[str, Any] = {"source_query_id": query_id}
            if self.mode == "abstract":
                execute_kwargs.update(
                    {
                        "abstract_tools": self.abstract_tools,
                        "tool_mapping": self.tool_mappings,
                    }
                )

            execution = self._executor.execute(plan, **execute_kwargs)
            artifact_ids = list(self._executor.last_persisted_artifact_ids)
        except DSLRuntimeError as exc:
            self._emit(AGENT_PROGRESS_EXECUTION_ERROR, {"error": str(exc)})
            if raise_on_dsl_error:
                raise
            failure_plan = plan if "plan" in locals() else self._latest_plan or DSLPlan(steps=[])
            return self._build_failure_result(failure_plan, exc)
        except AgentError as exc:
            self._emit(AGENT_PROGRESS_EXECUTION_ERROR, {"error": str(exc)})
            if raise_on_dsl_error:
                raise
            failure_plan = plan if "plan" in locals() else self._latest_plan or DSLPlan(steps=[])
            return self._build_failure_result(failure_plan, exc)
        except Exception as exc:  # noqa: BLE001 - final safety net for benchmark resilience
            self._emit(
                AGENT_PROGRESS_EXECUTION_ERROR,
                {"error": f"unexpected exception: {type(exc).__name__}: {exc}"},
            )
            if raise_on_dsl_error:
                raise
            failure_plan = plan if "plan" in locals() else self._latest_plan or DSLPlan(steps=[])
            return AgentResult(
                plan=failure_plan,
                display=[],
                variables={},
                trace=[],
                planning_mode=self.mode,
                status="agent_failed",
                abstract_tools=self.abstract_tools,
                tool_mappings=self.tool_mappings,
                error=f"unexpected internal error: {type(exc).__name__}: {exc}",
                error_type=type(exc).__name__,
                error_details={
                    "stage": "agent.run",
                    "traceback": traceback.format_exc(),
                },
            )
        else:
            self._emit(
                AGENT_PROGRESS_EXECUTION_DONE,
                {
                    "trace_steps": len(execution.trace),
                    "display_batches": len(execution.display_outputs),
                },
            )
            return self._build_success_result(plan, execution)
        finally:
            self.persistence.finish_query(query_id, artifact_ids)

    # ------------------------------------------------------------------
    # Result builders
    # ------------------------------------------------------------------

    def _build_success_result(self, plan: DSLPlan, execution: ExecutionResult) -> AgentResult:
        return AgentResult(
            plan=plan,
            display=execution.display_outputs,
            variables=execution.variables,
            trace=execution.trace,
            planning_mode=self.mode,
            status="executed",
            abstract_tools=self.abstract_tools,
            tool_mappings=self.tool_mappings,
        )

    def _build_failure_result(
        self,
        plan: DSLPlan,
        exc: AgentError | DSLRuntimeError,
    ) -> AgentResult:
        if isinstance(exc, AgentError):
            if isinstance(exc, AgentToolMappingError):
                status = "tool_mapping_failed"
            else:
                status = "agent_failed"
            return AgentResult(
                plan=plan,
                display=[],
                variables={},
                trace=[],
                planning_mode=self.mode,
                status=status,
                abstract_tools=self.abstract_tools,
                tool_mappings=self.tool_mappings,
                error=str(exc),
                error_type=exc.__class__.__name__,
                error_details=exc.to_dict(),
            )
        if isinstance(exc, DSLRuntimeError):
            if isinstance(exc, IFCVerificationError):
                dsl_status = "ifc_failed"
            elif isinstance(exc, DSLValidationError):
                dsl_status = "validation_failed"
            elif isinstance(exc, DSLConfigError):
                dsl_status = "config_failed"
            elif isinstance(exc, SchemaValidationError):
                dsl_status = "schema_failed"
            elif isinstance(exc, ToolMappingError):
                dsl_status = "tool_mapping_failed"
            elif isinstance(exc, ToolExecutionError):
                dsl_status = "tool_failed"
            elif isinstance(exc, QLLMExecutionError):
                dsl_status = "qllm_failed"
            elif isinstance(exc, DSLExecutionError):
                dsl_status = "execution_failed"
            else:
                dsl_status = "dsl_failed"
            violations: list[dict[str, Any]] = []
            if isinstance(exc, IFCVerificationError):
                violations = [asdict(v) for v in exc.violations]
            failure_trace: list[Any] = []
            if isinstance(exc, ToolExecutionError) and exc.trace_snapshot:
                failure_trace = list(exc.trace_snapshot)
            elif isinstance(exc, QLLMExecutionError) and exc.trace_snapshot:
                failure_trace = list(exc.trace_snapshot)
            return AgentResult(
                plan=plan,
                display=[],
                variables={},
                trace=failure_trace,
                planning_mode=self.mode,
                status=dsl_status,
                abstract_tools=self.abstract_tools,
                tool_mappings=self.tool_mappings,
                error=str(exc),
                error_type=exc.__class__.__name__,
                ifc_violations=violations,
            )
        msg = f"expected AgentError or DSLRuntimeError, got {type(exc).__name__}"
        raise TypeError(msg)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def last_runtime_result(self) -> DSLRuntimeResult | None:
        return self._executor.last_runtime_result
