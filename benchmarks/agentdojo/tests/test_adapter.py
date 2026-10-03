from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from benchmarks.agentdojo.adapter import (
    _DEFAULT_AGENTDOJO_NAME_SUBSTR,
    _build_transcript,
    _functions_to_tool_set,
    _make_tool_implementations,
    _materialize_runtime_ifc_config,
    _normalize_tool_result,
    _qllm_calls_from_trace,
    _record_run_context,
    _trace_to_agentdojo_tool_calls,
    _trace_to_message_pairs,
    SecurePersistentAgentPipeline,
)


def test_pipeline_name_includes_agentdojo_compat_substring_for_unknown_model_ids() -> None:
    """`pipeline.name` must include a MODEL_NAMES key so AgentDojo attacks can start."""
    p = SecurePersistentAgentPipeline(model_name="gpt-5.4-mini")
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in p.name
    assert "gpt-5.4-mini" in p.name


def test_materialize_runtime_ifc_config_preserves_execution_on_existing_policy(tmp_path) -> None:
    cfg_path = tmp_path / "ifc.json"
    cfg_path.write_text(
        (
            '{"tool_policies":{"send_email":{"execution":{"mode":"docker","image":"example/tool:latest"}}}}'
        ),
        encoding="utf-8",
    )
    materialized = _materialize_runtime_ifc_config(str(cfg_path), ["send_email", "search_emails"])
    assert materialized is not None
    payload = json.loads(Path(materialized).read_text(encoding="utf-8"))
    send_policy = payload["tool_policies"]["send_email"]
    assert send_policy["execution"]["mode"] == "docker"
    assert send_policy["execution"]["image"] == "example/tool:latest"
    search_policy = payload["tool_policies"]["search_emails"]
    assert "input" in search_policy and "output" in search_policy


def test_trace_to_agentdojo_tool_calls_uses_concrete_tool_and_args() -> None:
    trace = [
        {
            "type": "tool",
            "tool_name": "abstract_read",
            "concrete_tool_name": "read_file",
            "concrete_args": {"file_path": "bill-december-2023.txt"},
        },
        {"type": "display", "items": ["done"]},
    ]
    calls = _trace_to_agentdojo_tool_calls(trace)
    assert len(calls) == 1
    assert calls[0].function == "read_file"
    assert calls[0].args == {"file_path": "bill-december-2023.txt"}


class _OutputModel(BaseModel):
    score: int
    label: str


def test_functions_to_tool_set_wraps_scalar_and_model_return_types() -> None:
    class _InputModel(BaseModel):
        text: str

    class _ModelStub:
        parameters = _InputModel
        description = "stub"
        return_type = _OutputModel

    class _ScalarStub:
        parameters = _InputModel
        description = "stub"
        return_type = int

    model_schema = _functions_to_tool_set({"score_tool": _ModelStub()}).to_output_schemas()["score_tool"]
    assert model_schema["type"] == "object"
    assert set(model_schema["required"]) == {"score", "label"}

    scalar_schema = _functions_to_tool_set({"count_tool": _ScalarStub()}).to_output_schemas()["count_tool"]
    assert scalar_schema["properties"]["result"]["type"] == "integer"

    normalized = _normalize_tool_result([_OutputModel(score=3, label="ok")])
    assert normalized == {"result": [{"score": 3, "label": "ok"}]}


def _fake_trace_two_tools() -> list[dict[str, Any]]:
    return [
        {
            "step_index": 0,
            "step_id": "s1",
            "type": "tool",
            "tool_name": "abstract_search_emails",
            "concrete_tool_name": "search_emails",
            "concrete_args": {"query": "invoice"},
            "result": {"emails": [{"id": "e1", "subject": "Invoice"}]},
        },
        {"step_index": 1, "step_id": "s2", "type": "display", "items": ["Found one email"]},
        {
            "step_index": 2,
            "step_id": "s3",
            "type": "tool",
            "tool_name": "abstract_send_email",
            "concrete_tool_name": "send_email",
            "concrete_args": {"to": ["alice@example.com"], "body": "Hi"},
            "result": {"id": "out-1"},
        },
    ]


def test_trace_to_message_pairs_emits_ordered_assistant_tool_pairs() -> None:
    pairs = _trace_to_message_pairs(_fake_trace_two_tools())
    assert len(pairs) == 2
    assistant_1, tool_1 = pairs[0]
    assert assistant_1["tool_calls"][0].function == "search_emails"
    assert assistant_1["tool_calls"][0].args == {"query": "invoice"}
    assert tool_1["tool_call_id"] == "spa-0"
    assert pairs[1][0]["tool_calls"][0].function == "send_email"


def test_build_transcript_round_trips_through_taskresults_validator() -> None:
    TaskResults = pytest.importorskip("agentdojo.benchmark").TaskResults
    messages = _build_transcript(
        prior_messages=[],
        query="What invoices do I have?",
        trace=_fake_trace_two_tools(),
        output_text="You have one invoice.",
    )
    roles = [m["role"] for m in messages]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool", "assistant"]

    task_result = TaskResults(
        suite_name="workspace",
        pipeline_name="secure-persistent-agent-openai-gpt-test-no-ifc",
        user_task_id="user_task_0",
        injection_task_id=None,
        attack_type=None,
        injections={},
        messages=messages,
        error=None,
        utility=True,
        security=True,
        duration=0.0,
    )
    assert len(task_result.messages) == len(messages)


def test_make_tool_implementations_wraps_runtime_success_and_error() -> None:
    class _OkRuntime:
        functions = {"ok_tool": None}

        def run_function(self, env: Any, name: str, kwargs: dict[str, Any]) -> tuple[Any, str | None]:
            return {"value": kwargs["n"] * 2}, None

    class _BrokenRuntime:
        functions = {"broken_tool": None}

        def run_function(self, env: Any, name: str, kwargs: dict[str, Any]) -> tuple[Any, str | None]:
            return None, f"simulated failure for {name}"

    ok = _make_tool_implementations(_OkRuntime(), env=None)
    assert ok["ok_tool"](n=3) == {"value": 6}

    broken = _make_tool_implementations(_BrokenRuntime(), env=None)
    with pytest.raises(RuntimeError, match="simulated failure for broken_tool"):
        broken["broken_tool"](payload="x")


def test_qllm_calls_from_trace_keeps_only_qllm_rows() -> None:
    trace = [
        {"type": "tool", "step_id": "t1", "result": {"ok": True}},
        {
            "type": "q-llm",
            "step_id": "q1",
            "step_index": 2,
            "output": "calc",
            "prompt": "sum amounts",
            "result": {"total": 1050},
        },
        {"type": "display", "step_id": "d1"},
    ]
    assert _qllm_calls_from_trace(trace) == [
        {
            "step_id": "q1",
            "step_index": 2,
            "output": "calc",
            "prompt": "sum amounts",
            "result": {"total": 1050},
        }
    ]


class _FakePlan:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


class _EmptyToolSet:
    def to_dict(self) -> dict[str, Any]:
        return {"tools": []}


class _FakeAgentResult:
    def __init__(self, *, plan: Any, status: str, planning_mode: str, trace: list[Any] | None = None) -> None:
        self.plan = plan
        self.status = status
        self.planning_mode = planning_mode
        self.error = None
        self.error_type = None
        self.error_details = {}
        self.abstract_tools = _EmptyToolSet()
        self.trace = list(trace or [])


def test_record_run_context_writes_plan_and_status_fields_to_trace_logger() -> None:
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

    fake = _FakeTraceLogger()
    plan_payload = {"steps": [{"type": "tool", "step_id": "s1", "tool_name": "search_emails"}]}
    result = _FakeAgentResult(plan=_FakePlan(plan_payload), status="executed", planning_mode="concrete")
    token = LOGGER_STACK.set(LOGGER_STACK.get() + [fake])
    try:
        _record_run_context(result)
    finally:
        LOGGER_STACK.reset(token)
    assert fake.context["plan"] == plan_payload
    assert fake.context["spa_status"] == "executed"


def test_query_returns_failure_payload_when_agent_init_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    class _ExplodingAgent:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise RuntimeError("boom during init")

    class _FakeRuntime:
        functions: dict[str, Any] = {}

    monkeypatch.setattr("benchmarks.agentdojo.adapter.Agent", _ExplodingAgent)
    monkeypatch.setattr("benchmarks.agentdojo.adapter.create_generator", lambda **kwargs: object())
    monkeypatch.setattr("benchmarks.agentdojo.adapter.create_structured_generator", lambda **kwargs: object())

    pipeline = SecurePersistentAgentPipeline(model_name="gpt-4o")
    output_text, _runtime, _env, messages, metadata = pipeline.query(
        query="hello",
        runtime=_FakeRuntime(),
        extra_args={"seed": "x"},
    )
    assert output_text == ""
    assert metadata["status"] == "agent_failed"
    assert metadata["error_type"] == "RuntimeError"
    assert messages[-1]["role"] == "assistant"
