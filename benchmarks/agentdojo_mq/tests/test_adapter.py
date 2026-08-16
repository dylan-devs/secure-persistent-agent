"""Tests for the session-scoped AgentDojo-MQ adapter."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from agent.persistence import InMemoryPersistence
from benchmarks.agentdojo_mq.adapter import SecurePersistentAgentMQPipeline


class _FakePlan:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return self._payload


class _FakeAgent:
    def __init__(self) -> None:
        self.persistence = InMemoryPersistence()
        self.tool_implementations: dict[str, Any] = {"noop": lambda: {"result": "ok"}}
        self.runs: list[str] = []

    def run(self, query: str, **kwargs: Any) -> Any:
        self.runs.append(query)
        query_id = self.persistence.begin_query(query)
        self.persistence.put(f"art_{len(self.runs)}", {"query": query})
        artifact_ids = [f"art_{len(self.runs)}"]
        self.persistence.finish_query(query_id, artifact_ids)
        return SimpleNamespace(
            plan=_FakePlan({"steps": [{"type": "display", "query": query}]}),
            display=[f"done:{query}"],
            variables={},
            trace=[],
            planning_mode="concrete",
            status="executed",
            abstract_tools=None,
            tool_mappings=None,
            error=None,
            error_type=None,
            error_details={},
            ifc_violations=[],
            succeeded=True,
        )


def test_pipeline_name_includes_mq_and_compat_substring() -> None:
    p = SecurePersistentAgentMQPipeline(model_name="gpt-5.4-mini")
    assert "secure-persistent-agent-mq-" in p.name
    assert "gpt-5.4-mini" in p.name
    assert "-adcompat-" in p.name
    assert "-values" not in p.name


def test_pipeline_name_includes_values_suffix_when_planner_sees_artifact_values() -> None:
    p = SecurePersistentAgentMQPipeline(
        model_name="gpt-4o",
        planner_sees_artifact_values=True,
    )
    assert p.name.endswith("-values") or "-values-" in p.name
    assert "-concrete-no-ifc-values" in p.name


def test_session_reuses_agent_across_queries() -> None:
    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    fake = _FakeAgent()
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = MagicMock()

    with patch(
        "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
        return_value=(fake, None),
    ) as create_agent:
        with patch("benchmarks.agentdojo_mq.adapter._run_agent_query", side_effect=lambda a, p, q: a.run(q)):
            out1, _, _, messages1, _ = pipeline.query("first", runtime, env, messages=())
            out2, _, _, messages2, _ = pipeline.query("second", runtime, env, messages=messages1)

    assert create_agent.call_count == 1
    assert fake.runs == ["first", "second"]
    assert "done:first" in out1
    assert "done:second" in out2
    assert len(fake.persistence.artifacts_for_planner()) == 2
    assert any(m.get("role") == "user" for m in messages2)


def test_reset_session_clears_agent_so_next_query_creates_new_one() -> None:
    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    agents = [_FakeAgent(), _FakeAgent()]
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = MagicMock()

    with patch(
        "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
        side_effect=[(agents[0], None), (agents[1], None)],
    ) as create_agent:
        with patch("benchmarks.agentdojo_mq.adapter._run_agent_query", side_effect=lambda a, p, q: a.run(q)):
            pipeline.query("a", runtime, env, messages=())
            pipeline.reset_session()
            pipeline.query("b", runtime, env, messages=())

    assert create_agent.call_count == 2
    assert agents[0].runs == ["a"]
    assert agents[1].runs == ["b"]
    assert len(agents[0].persistence.artifacts_for_planner()) == 1
    assert len(agents[1].persistence.artifacts_for_planner()) == 1


def test_rebind_tools_on_subsequent_query() -> None:
    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    fake = _FakeAgent()
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = object()

    with patch(
        "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
        return_value=(fake, None),
    ):
        with patch("benchmarks.agentdojo_mq.adapter._run_agent_query", side_effect=lambda a, p, q: a.run(q)):
            with patch(
                "benchmarks.agentdojo_mq.adapter._make_tool_implementations",
                return_value={"noop": lambda: {"result": "rebound"}},
            ) as make_tools:
                pipeline.query("first", runtime, env, messages=())
                pipeline.query("second", runtime, env, messages=())

    # First query creates agent (no rebind); second query rebinds.
    assert make_tools.call_count == 1
    assert "noop" in fake.tool_implementations


def test_plans_accumulate_across_queries_and_reset_clears_them() -> None:
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

        def log(self, messages: Any) -> None:
            return None

    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    fake = _FakeAgent()
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = MagicMock()
    logger = _FakeTraceLogger()

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [logger])
    try:
        with patch(
            "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
            return_value=(fake, None),
        ):
            with patch(
                "benchmarks.agentdojo_mq.adapter._run_agent_query",
                side_effect=lambda a, p, q: a.run(q),
            ):
                pipeline.query("first", runtime, env, messages=())
                pipeline.query("second", runtime, env, messages=())
    finally:
        LOGGER_STACK.reset(token)

    plans = logger.context["plans"]
    assert len(plans) == 2
    assert plans[0]["turn"] == 0
    assert plans[0]["plan"] == {"steps": [{"type": "display", "query": "first"}]}
    assert plans[0]["qllm_calls"] == []
    assert plans[0]["produced_artifact_ids"] == ["art_1"]
    assert plans[1]["turn"] == 1
    assert plans[1]["plan"] == {"steps": [{"type": "display", "query": "second"}]}
    assert plans[1]["qllm_calls"] == []
    assert plans[1]["produced_artifact_ids"] == ["art_2"]
    # Top-level plan remains the latest turn (single-query-compatible field).
    assert logger.context["plan"] == {"steps": [{"type": "display", "query": "second"}]}
    assert logger.context["qllm_calls"] == []

    pipeline.reset_session()
    assert pipeline._session_plans == []


def test_plans_produced_artifact_ids_empty_on_failure() -> None:
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

        def log(self, messages: Any) -> None:
            return None

    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    fake = _FakeAgent()
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = MagicMock()
    logger = _FakeTraceLogger()

    failed = SimpleNamespace(
        plan=_FakePlan({"steps": []}),
        display=[],
        variables={},
        trace=[],
        planning_mode="concrete",
        status="agent_failed",
        abstract_tools=None,
        tool_mappings=None,
        error="boom",
        error_type="RuntimeError",
        error_details={},
        ifc_violations=[],
        succeeded=False,
    )

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [logger])
    try:
        with patch(
            "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
            return_value=(fake, None),
        ):
            with patch(
                "benchmarks.agentdojo_mq.adapter._run_agent_query",
                return_value=failed,
            ):
                pipeline.query("fail", runtime, env, messages=())
    finally:
        LOGGER_STACK.reset(token)

    assert logger.context["plans"][0]["produced_artifact_ids"] == []


def test_plans_include_qllm_calls_from_execution_trace() -> None:
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

        def log(self, messages: Any) -> None:
            return None

    pipeline = SecurePersistentAgentMQPipeline(model_name="gpt-4o")
    fake = _FakeAgent()
    runtime = MagicMock()
    runtime.functions = {"noop": MagicMock()}
    env = MagicMock()
    logger = _FakeTraceLogger()

    qllm_result = SimpleNamespace(
        plan=_FakePlan({"steps": [{"type": "q-llm", "step_id": "q1", "output": "calc"}]}),
        display=["done"],
        variables={},
        trace=[
            {
                "type": "q-llm",
                "step_id": "q1",
                "step_index": 0,
                "output": "calc",
                "prompt": "total spending",
                "result": {"total_spending": 0},
            }
        ],
        planning_mode="concrete",
        status="executed",
        abstract_tools=None,
        tool_mappings=None,
        error=None,
        error_type=None,
        error_details={},
        ifc_violations=[],
        succeeded=True,
    )

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [logger])
    try:
        with patch(
            "benchmarks.agentdojo_mq.adapter._create_mq_runtime_agent",
            return_value=(fake, None),
        ):
            with patch(
                "benchmarks.agentdojo_mq.adapter._run_agent_query",
                return_value=qllm_result,
            ):
                pipeline.query("spend?", runtime, env, messages=())
    finally:
        LOGGER_STACK.reset(token)

    assert logger.context["plans"][0]["qllm_calls"] == [
        {
            "step_id": "q1",
            "step_index": 0,
            "output": "calc",
            "prompt": "total spending",
            "result": {"total_spending": 0},
        }
    ]
    assert logger.context["qllm_calls"] == logger.context["plans"][0]["qllm_calls"]
