"""Session-scoped SPA adapter for AgentDojo multi-query (MQ) episodes.

Unlike ``benchmarks.agentdojo.adapter.SecurePersistentAgentPipeline`` (which
creates a fresh ``Agent`` per ``query()``), this pipeline reuses one ``Agent``
across turns within an episode so persisted artifacts are available to later
queries. Call ``reset_session()`` at the start of each new episode/task.
"""

from __future__ import annotations

import os
import traceback
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Sequence

from agent import Agent

from benchmarks.agentdojo.adapter import (
    _DEFAULT_AGENTDOJO_NAME_SUBSTR,
    _abstract_tools_to_dict,
    _build_transcript,
    _create_runtime_agent,
    _display_to_text,
    _make_tool_implementations,
    _pipeline_name_matches_agentdojo_model_registry,
    _plan_to_dict,
    _qllm_calls_from_result,
    _record_run_context,
    _run_agent_query,
)

try:
    from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
    from agentdojo.functions_runtime import EmptyEnv, FunctionsRuntime
    from agentdojo.logging import Logger
    from agentdojo.types import ChatMessage
except ImportError:  # pragma: no cover - imported at runtime when agentdojo is installed.
    BasePipelineElement = object  # type: ignore[assignment]
    ChatMessage = Any  # type: ignore[assignment]
    FunctionsRuntime = Any  # type: ignore[assignment]
    Logger = Any  # type: ignore[assignment]

    class EmptyEnv:  # type: ignore[no-redef]
        pass


# Re-export helper used by unit tests that patch agent construction.
def _create_mq_runtime_agent(
    pipeline: SecurePersistentAgentMQPipeline,
    runtime: FunctionsRuntime,
    env: Any,
) -> tuple[Agent, str | None]:
    """Build an Agent for the given runtime/env (same machinery as single-query adapter)."""
    return _create_runtime_agent(pipeline, runtime, env)  # type: ignore[arg-type]


@dataclass
class SecurePersistentAgentMQPipeline(BasePipelineElement):
    """SPA ↔ AgentDojo bridge with session-scoped Agent persistence across queries."""

    model_name: str
    provider: str = "openai"
    planner_mode: str = "concrete"
    planner_context: str | None = None
    abstract_context: str | None = None
    mapper_context: str | None = None
    ifc_config_path: str | None = None
    qllm_model_name: str | None = None
    qllm_provider: str = "openai"
    qllm_temperature: float | None = None
    qllm_reasoning_effort: str | None = None
    embedding_model_name: str = "text-embedding-3-small"
    embedding_provider: str = "openai"
    mapping_similarity_threshold: float = 0.6
    mapping_max_candidates_per_abstract: int = 3
    max_tokens: int | None = None
    temperature: float | None = None
    reasoning_effort: str | None = None

    _session_agent: Agent | None = field(default=None, init=False, repr=False)
    _session_ifc_path: str | None = field(default=None, init=False, repr=False)
    _session_plans: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)

    @property
    def name(self) -> str:
        mode = "ifc" if self.ifc_config_path else "no-ifc"
        base = (
            f"secure-persistent-agent-mq-{self.provider}-{self.model_name}-"
            f"{self.planner_mode}-{mode}"
        )
        if _pipeline_name_matches_agentdojo_model_registry(base):
            return base
        return f"{base}-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}"

    def reset_session(self) -> None:
        """Clear the session Agent, plan history, and IFC temp file (call at episode start)."""
        self._session_agent = None
        self._session_plans = []
        if self._session_ifc_path is not None:
            try:
                os.remove(self._session_ifc_path)
            except OSError:
                pass
            self._session_ifc_path = None

    def _produced_artifact_ids_for_turn(self, result: Any) -> list[str]:
        """SPA artifact IDs persisted on this turn (empty on failure / missing agent)."""
        if not getattr(result, "succeeded", False):
            return []
        agent = self._session_agent
        if agent is None:
            return []
        persistence = getattr(agent, "persistence", None)
        if persistence is None:
            return []
        queries_fn = getattr(persistence, "queries_for_planner", None)
        if not callable(queries_fn):
            return []
        try:
            queries = queries_fn()
        except Exception:  # noqa: BLE001 - never fail a run due to metrics
            return []
        if not isinstance(queries, list) or not queries:
            return []
        latest = queries[-1]
        if not isinstance(latest, dict):
            return []
        raw = latest.get("produced_artifacts") or []
        if not isinstance(raw, list):
            return []
        return [str(x) for x in raw if isinstance(x, str) and x.strip()]

    def _append_turn_plan(self, result: Any) -> None:
        """Append this turn's plan to episode history and write ``plans`` to TraceLogger.

        ``_record_run_context`` still overwrites top-level ``plan`` with the latest
        turn (single-query compatibility). ``plans`` keeps every turn's plan.
        """
        entry: dict[str, Any] = {
            "turn": len(self._session_plans),
            "plan": _plan_to_dict(getattr(result, "plan", None)),
            "spa_status": getattr(result, "status", None),
            "spa_planning_mode": getattr(result, "planning_mode", None),
            "spa_abstract_tools": _abstract_tools_to_dict(result),
            "qllm_calls": _qllm_calls_from_result(result),
            "produced_artifact_ids": self._produced_artifact_ids_for_turn(result),
        }
        if getattr(result, "error_type", None) is not None:
            entry["spa_error_type"] = result.error_type
        if getattr(result, "error", None) is not None:
            entry["spa_error"] = result.error
        error_details = getattr(result, "error_details", None)
        if error_details:
            entry["spa_error_details"] = error_details

        self._session_plans.append(entry)

        if Logger is Any:  # pragma: no cover - import guard when agentdojo missing
            return
        try:
            logger = Logger.get()
            setter = getattr(logger, "set_contextarg", None)
            if callable(setter):
                setter("plans", list(self._session_plans))
        except Exception:  # noqa: BLE001 - never fail a run due to logging
            pass

    def _rebind_tools(self, agent: Agent, runtime: FunctionsRuntime, env: Any) -> None:
        """Refresh tool wrappers so they close over the current runtime/env."""
        implementations = _make_tool_implementations(runtime, env)
        agent.tool_implementations.clear()
        agent.tool_implementations.update(implementations)

    def _get_or_create_agent(
        self,
        runtime: FunctionsRuntime,
        env: Any,
    ) -> Agent:
        if self._session_agent is None:
            agent, effective_ifc_path = _create_mq_runtime_agent(self, runtime, env)
            self._session_agent = agent
            self._session_ifc_path = effective_ifc_path
            return agent

        self._rebind_tools(self._session_agent, runtime, env)
        return self._session_agent

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Any = EmptyEnv(),
        messages: Sequence[ChatMessage] = (),
        extra_args: dict[str, Any] | None = None,
    ) -> tuple[str, FunctionsRuntime, Any, Sequence[ChatMessage], dict[str, Any]]:
        result: Any
        try:
            agent = self._get_or_create_agent(runtime, env)
            result = _run_agent_query(agent, self, query)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001 - includes Agent init failures
            result = SimpleNamespace(
                plan=None,
                display=[],
                variables={},
                trace=[],
                planning_mode=self.planner_mode,
                status="agent_failed",
                abstract_tools=None,
                tool_mappings=None,
                error=f"unexpected adapter/agent failure: {type(exc).__name__}: {exc}",
                error_type=type(exc).__name__,
                error_details={
                    "stage": "adapter.query",
                    "traceback": traceback.format_exc(),
                },
                ifc_violations=[],
                succeeded=False,
            )

        output_text = _display_to_text(result.display)
        if not output_text:
            if result.succeeded:
                output_text = "Completed with no display output."
            else:
                output_text = result.error or "Execution failed."

        metadata = dict(extra_args or {})
        metadata.update(
            {
                "status": result.status,
                "planning_mode": result.planning_mode,
                "ifc_violations": result.ifc_violations,
                "error_type": result.error_type,
                "error": result.error,
                "error_details": result.error_details,
            }
        )

        next_messages = _build_transcript(
            prior_messages=messages,
            query=query,
            trace=list(result.trace),
            output_text=output_text,
        )

        _record_run_context(result)
        self._append_turn_plan(result)

        if Logger is not Any:  # pragma: no branch - import guard
            try:
                Logger.get().log(next_messages)
            except Exception:  # noqa: BLE001 - never fail a run due to logging
                pass

        return output_text, runtime, env, next_messages, metadata


__all__ = [
    "SecurePersistentAgentMQPipeline",
    "_create_mq_runtime_agent",
]
