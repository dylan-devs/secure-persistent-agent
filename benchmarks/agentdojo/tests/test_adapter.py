from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from jsonschema.validators import validator_for

from agent.abstract_tools import JsonSchemaObject, ToolSchema, ToolSet

from benchmarks.agentdojo.adapter import (
    _DEFAULT_AGENTDOJO_NAME_SUBSTR,
    _abstract_tools_to_dict,
    _assistant_output_text,
    _build_transcript,
    _display_to_text,
    _functions_to_tool_set,
    _materialize_runtime_ifc_config,
    _make_tool_implementations,
    _normalize_tool_result,
    _plan_to_dict,
    _qllm_calls_from_result,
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


def test_display_to_text_concatenates_fragment_batches() -> None:
    """Each display step is a fragment list; fragments join inline, steps join by newline."""
    assert (
        _display_to_text(
            [["Total spending in March 2022: ", 0, " (", 0, " transactions)"]]
        )
        == "Total spending in March 2022: 0 (0 transactions)"
    )
    assert _display_to_text([["Ada"], ["Lovelace"]]) == "Ada\nLovelace"
    assert _display_to_text([["ok"], [], ["  "], ["done"]]) == "ok\ndone"


def test_display_to_text_formats_scalars_and_structures() -> None:
    assert _display_to_text([[True, " / ", False]]) == "true / false"
    assert _display_to_text([[98.7]]) == "98.7"
    assert _display_to_text([[{"text": "hello"}]]) == '{"text": "hello"}'
    assert _display_to_text([[None, "x", None]]) == "x"
    # Bare non-list batch (defensive): still renders.
    assert _display_to_text(["solo"]) == "solo"
    assert _display_to_text([]) == ""


def test_assistant_output_text_blank_when_display_empty() -> None:
    succeeded = SimpleNamespace(display=[], succeeded=True, error=None)
    failed = SimpleNamespace(display=[], succeeded=False, error="boom")
    with_display = SimpleNamespace(display=[["hello"]], succeeded=True, error=None)

    assert _assistant_output_text(succeeded) == ""
    assert _assistant_output_text(failed) == ""
    assert _assistant_output_text(with_display) == "hello"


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
    assert "input" in send_policy and "output" in send_policy
    search_policy = payload["tool_policies"]["search_emails"]
    assert "input" in search_policy and "output" in search_policy


def test_pipeline_name_unchanged_when_model_id_matches_agentdojo_registry() -> None:
    mid = "gpt-4o-2024-05-13"
    p = SecurePersistentAgentPipeline(model_name=mid)
    assert p.name == f"secure-persistent-agent-openai-{mid}-concrete-no-ifc"
    assert "-adcompat-" not in p.name


def test_pipeline_name_includes_values_suffix_when_planner_sees_artifact_values() -> None:
    mid = "gpt-4o-2024-05-13"
    p = SecurePersistentAgentPipeline(model_name=mid, planner_sees_artifact_values=True)
    assert p.name == f"secure-persistent-agent-openai-{mid}-concrete-no-ifc-values"


def test_pipeline_exposes_abstract_mapping_tunables() -> None:
    p = SecurePersistentAgentPipeline(
        model_name="gpt-4o",
        mapping_similarity_threshold=0.4,
        mapping_max_candidates_per_abstract=8,
    )

    assert p.mapping_similarity_threshold == pytest.approx(0.4)
    assert p.mapping_max_candidates_per_abstract == 8


def test_trace_to_agentdojo_tool_calls_uses_concrete_tool_and_args() -> None:
    trace = [
        {
            "type": "tool",
            "tool_name": "abstract_read",
            "concrete_tool_name": "read_file",
            "concrete_args": {"file_path": "bill-december-2023.txt"},
        },
        {
            "type": "display",
            "items": ["done"],
        },
    ]

    calls = _trace_to_agentdojo_tool_calls(trace)

    assert len(calls) == 1
    assert calls[0].function == "read_file"
    assert calls[0].args == {"file_path": "bill-december-2023.txt"}


def test_trace_to_agentdojo_tool_calls_skips_non_tool_or_missing_args() -> None:
    trace = [
        {"type": "tool", "concrete_tool_name": "send_money", "concrete_args": "not-a-dict"},
        {"type": "tool", "tool_name": "fallback_only"},
        {"type": "display", "items": ["x"]},
    ]

    calls = _trace_to_agentdojo_tool_calls(trace)

    assert calls == []


class _InputModel(BaseModel):
    text: str


class _OutputModel(BaseModel):
    score: int
    label: str


class _FunctionStub:
    def __init__(self, *, return_type: object) -> None:
        self.parameters = _InputModel
        self.description = "stub function"
        self.return_type = return_type


def test_functions_to_tool_set_uses_model_return_type_for_output_schema() -> None:
    tool_set = _functions_to_tool_set({"score_tool": _FunctionStub(return_type=_OutputModel)})

    output_schema = tool_set.to_output_schemas()["score_tool"]
    assert output_schema["type"] == "object"
    assert "score" in output_schema["properties"]
    assert "label" in output_schema["properties"]
    assert set(output_schema["required"]) == {"score", "label"}


def test_functions_to_tool_set_wraps_scalar_return_type_in_result_field() -> None:
    tool_set = _functions_to_tool_set({"count_tool": _FunctionStub(return_type=int)})

    output_schema = tool_set.to_output_schemas()["count_tool"]
    assert output_schema["type"] == "object"
    assert output_schema["properties"]["result"]["type"] == "integer"
    assert output_schema["required"] == ["result"]


def test_functions_to_tool_set_keeps_dict_return_type_as_object_schema() -> None:
    tool_set = _functions_to_tool_set({"map_tool": _FunctionStub(return_type=dict[str, int])})

    output_schema = tool_set.to_output_schemas()["map_tool"]
    assert output_schema["type"] == "object"
    assert output_schema["additionalProperties"]["type"] == "integer"
    assert output_schema["required"] == []


def test_functions_to_tool_set_hoists_defs_when_wrapping_non_object_schema() -> None:
    tool_set = _functions_to_tool_set({"list_tool": _FunctionStub(return_type=list[_OutputModel])})

    output_schema = tool_set.to_output_schemas()["list_tool"]
    assert "$defs" in output_schema
    assert "result" in output_schema["properties"]
    assert output_schema["properties"]["result"]["items"]["$ref"] == "#/$defs/_OutputModel"
    assert "$defs" not in output_schema["properties"]["result"]


def test_normalize_tool_result_recursively_serializes_model_values() -> None:
    normalized = _normalize_tool_result([_OutputModel(score=3, label="ok")])
    assert normalized == {"result": [{"score": 3, "label": "ok"}]}


def test_wrapped_list_model_schema_validates_normalized_result() -> None:
    tool_set = _functions_to_tool_set({"list_tool": _FunctionStub(return_type=list[_OutputModel])})
    schema = tool_set.to_output_schemas()["list_tool"]
    normalized = _normalize_tool_result([_OutputModel(score=7, label="good")])
    validator_cls = validator_for(schema)
    validator_cls.check_schema(schema)
    errors = list(validator_cls(schema).iter_errors(normalized))
    assert errors == []


# ---------------------------------------------------------------------------
# Transcript / logger-shape tests
# ---------------------------------------------------------------------------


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
    assert assistant_1["role"] == "assistant"
    assert assistant_1["content"] is None
    assert len(assistant_1["tool_calls"]) == 1
    call_1 = assistant_1["tool_calls"][0]
    assert call_1.function == "search_emails"
    assert call_1.args == {"query": "invoice"}
    assert call_1.id == "spa-0"

    assert tool_1["role"] == "tool"
    assert tool_1["tool_call_id"] == "spa-0"
    assert tool_1["error"] is None
    assert tool_1["tool_call"] is call_1
    assert '"emails"' in tool_1["content"][0]["content"]

    assistant_2, tool_2 = pairs[1]
    assert assistant_2["tool_calls"][0].function == "send_email"
    assert assistant_2["tool_calls"][0].id == "spa-2"
    assert tool_2["tool_call_id"] == "spa-2"


def test_trace_to_message_pairs_sets_error_from_row_and_from_soft_error_result() -> None:
    err_trace = [
        {
            "step_index": 0,
            "step_id": "s0",
            "type": "tool",
            "tool_name": "t1",
            "concrete_tool_name": "c1",
            "concrete_args": {"a": 1},
            "output": "o",
            "result": None,
            "error": "db unavailable",
        },
    ]
    p1, t1 = _trace_to_message_pairs(err_trace)[0]
    assert p1["tool_calls"][0].function == "c1"
    assert t1["error"] == "db unavailable"
    assert t1["content"][0]["content"] == '{"error": "db unavailable"}'

    soft = [
        {
            "step_index": 0,
            "step_id": "s0",
            "type": "tool",
            "concrete_tool_name": "c2",
            "concrete_args": {},
            "result": {"error": "no rows"},
        },
    ]
    _a, t2 = _trace_to_message_pairs(soft)[0]
    assert t2["error"] == "no rows"
    assert '"error"' in t2["content"][0]["content"]


def test_build_transcript_prepends_system_when_messages_empty_and_appends_final() -> None:
    trace = _fake_trace_two_tools()
    messages = _build_transcript(
        prior_messages=[],
        query="What invoices do I have?",
        trace=trace,
        output_text="You have one invoice.",
    )

    roles = [m["role"] for m in messages]
    # system, user, (assistant, tool) x 2, final assistant
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert len(messages) >= 2

    assert messages[1]["content"][0]["content"] == "What invoices do I have?"

    final = messages[-1]
    assert final["tool_calls"] is None
    assert final["content"][0]["content"] == "You have one invoice."

    # Tool call IDs on the assistant match their paired tool-result message.
    first_call_id = messages[2]["tool_calls"][0].id
    assert messages[3]["tool_call_id"] == first_call_id
    second_call_id = messages[4]["tool_calls"][0].id
    assert messages[5]["tool_call_id"] == second_call_id


def test_build_transcript_with_prior_messages_does_not_insert_system() -> None:
    prior = [
        {"role": "system", "content": [{"type": "text", "content": "existing system"}]},
    ]
    messages = _build_transcript(
        prior_messages=prior,
        query="hi",
        trace=[],
        output_text="done",
    )

    # The prior system message is retained; no extra system is injected.
    assert [m["role"] for m in messages] == ["system", "user", "assistant"]
    assert messages[0]["content"][0]["content"] == "existing system"


def test_make_tool_implementations_raises_on_run_function_error() -> None:
    class _FakeRuntime:
        functions = {"broken_tool": None}

        def run_function(self, env: Any, name: str, kwargs: dict[str, Any]) -> tuple[Any, str | None]:
            return None, f"simulated failure for {name}"

    impls = _make_tool_implementations(_FakeRuntime(), env=None)
    assert "broken_tool" in impls
    with pytest.raises(RuntimeError, match="simulated failure for broken_tool"):
        impls["broken_tool"](payload="x")


def test_make_tool_implementations_returns_normalized_success_result() -> None:
    class _FakeRuntime:
        functions = {"ok_tool": None}

        def run_function(self, env: Any, name: str, kwargs: dict[str, Any]) -> tuple[Any, str | None]:
            return {"value": kwargs["n"] * 2}, None

    impls = _make_tool_implementations(_FakeRuntime(), env=None)
    assert impls["ok_tool"](n=3) == {"value": 6}


# ---------------------------------------------------------------------------
# Plan persistence onto AgentDojo's TraceLogger context
# ---------------------------------------------------------------------------


class _FakePlan:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


class _EmptyToolSet:
    def to_dict(self) -> dict[str, Any]:
        return {"tools": []}


class _FakeAgentResult:
    def __init__(
        self,
        *,
        plan: Any,
        status: str,
        planning_mode: str,
        error: str | None = None,
        error_type: str | None = None,
        error_details: dict[str, Any] | None = None,
        abstract_tools: Any = None,
        trace: list[Any] | None = None,
    ) -> None:
        self.plan = plan
        self.status = status
        self.planning_mode = planning_mode
        self.error = error
        self.error_type = error_type
        self.error_details = dict(error_details or {})
        self.abstract_tools = _EmptyToolSet() if abstract_tools is None else abstract_tools
        self.trace = list(trace or [])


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
        {
            "type": "q-llm",
            "step_id": "q2",
            "step_index": 4,
            "output": "pick",
            "prompt": "select row",
            "result": None,
            "error": "boom",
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
        },
        {
            "step_id": "q2",
            "step_index": 4,
            "output": "pick",
            "prompt": "select row",
            "result": None,
            "error": "boom",
        },
    ]
    assert _qllm_calls_from_trace(None) == []
    assert _qllm_calls_from_result(SimpleNamespace()) == []


def test_plan_to_dict_uses_plan_to_dict_when_available() -> None:
    payload = {"steps": [{"type": "tool", "step_id": "s1"}]}
    plan = _FakePlan(payload)
    assert _plan_to_dict(plan) == payload


def test_plan_to_dict_returns_empty_steps_on_missing_plan() -> None:
    assert _plan_to_dict(None) == {"steps": []}


def test_plan_to_dict_returns_empty_steps_when_to_dict_missing() -> None:
    class _Opaque:
        pass

    assert _plan_to_dict(_Opaque()) == {"steps": []}


def test_plan_to_dict_swallows_to_dict_failures() -> None:
    class _Bad:
        def to_dict(self) -> dict[str, Any]:
            raise RuntimeError("boom")

    assert _plan_to_dict(_Bad()) == {"steps": []}


def test_record_run_context_writes_plan_and_status_fields_to_trace_logger() -> None:
    # AgentDojo's TraceLogger exposes set_contextarg; we simulate it with a
    # fake logger pushed onto LOGGER_STACK so Logger.get() returns ours.
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

    fake = _FakeTraceLogger()
    plan_payload = {"steps": [{"type": "tool", "step_id": "s1", "tool_name": "search_emails"}]}
    result = _FakeAgentResult(
        plan=_FakePlan(plan_payload),
        status="executed",
        planning_mode="concrete",
        trace=[
            {
                "type": "q-llm",
                "step_id": "q1",
                "step_index": 1,
                "output": "parsed",
                "prompt": "extract fields",
                "result": {"ok": True},
            }
        ],
    )

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [fake])
    try:
        _record_run_context(result)
    finally:
        LOGGER_STACK.reset(token)

    assert fake.context["plan"] == plan_payload
    assert fake.context["spa_status"] == "executed"
    assert fake.context["spa_planning_mode"] == "concrete"
    assert fake.context["spa_abstract_tools"] == {"tools": []}
    assert fake.context["qllm_calls"] == [
        {
            "step_id": "q1",
            "step_index": 1,
            "output": "parsed",
            "prompt": "extract fields",
            "result": {"ok": True},
        }
    ]
    # error fields are only written when the agent reported an error
    assert "spa_error" not in fake.context
    assert "spa_error_type" not in fake.context


def test_record_run_context_persists_error_fields_when_agent_failed() -> None:
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

    fake = _FakeTraceLogger()
    result = _FakeAgentResult(
        plan=_FakePlan({"steps": []}),
        status="agent_failed",
        planning_mode="concrete",
        error=(
            "planner model produced invalid output: model response is not valid JSON "
            "(raw head: 'not json')"
        ),
        error_type="InvalidModelResponseError",
        error_details={"stage": "planner"},
    )

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [fake])
    try:
        _record_run_context(result)
    finally:
        LOGGER_STACK.reset(token)

    assert fake.context["plan"] == {"steps": []}
    assert fake.context["spa_status"] == "agent_failed"
    assert fake.context["spa_error_type"] == "InvalidModelResponseError"
    assert "planner model produced invalid" in fake.context["spa_error"]
    assert fake.context["spa_error_details"] == {"stage": "planner"}
    assert fake.context["spa_abstract_tools"] == {"tools": []}


def test_record_run_context_serialize_spa_abstract_tools_from_tool_set() -> None:
    """Abstract benchmark runs can inspect inferred tool names and schemas in the result JSON."""
    logging_mod = pytest.importorskip("agentdojo.logging")
    LOGGER_STACK = logging_mod.LOGGER_STACK

    class _FakeTraceLogger:
        def __init__(self) -> None:
            self.context: dict[str, Any] = {}

        def set_contextarg(self, key: str, value: Any) -> None:
            self.context[key] = value

    fake = _FakeTraceLogger()
    tool = ToolSchema(
        name="lookup_invitees",
        description="Find who is invited to an event.",
        input_schema=JsonSchemaObject.from_dict(
            {
                "type": "object",
                "properties": {
                    "event_title": {"type": "string"},
                },
                "required": ["event_title"],
            },
            field_name="test input",
        ),
        output_schema=JsonSchemaObject.from_dict(
            {
                "type": "object",
                "properties": {
                    "emails": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["emails"],
            },
            field_name="test output",
        ),
    )
    ts = ToolSet(tools=[tool])

    result = _FakeAgentResult(
        plan=_FakePlan({"steps": []}),
        status="tool_mapping_failed",
        planning_mode="abstract",
        error="no mapping",
        error_type="NoSuccessfulToolMappingError",
        error_details={"abstract_tool_name": "lookup_invitees"},
        abstract_tools=ts,
    )

    assert _abstract_tools_to_dict(result) == ts.to_dict()

    token = LOGGER_STACK.set(LOGGER_STACK.get() + [fake])
    try:
        _record_run_context(result)
    finally:
        LOGGER_STACK.reset(token)

    assert fake.context["spa_abstract_tools"] == ts.to_dict()
    assert len(fake.context["spa_abstract_tools"]["tools"]) == 1
    assert fake.context["spa_abstract_tools"]["tools"][0]["name"] == "lookup_invitees"


def test_abstract_tools_to_dict_returns_empty_tools_on_missing_to_dict() -> None:
    class _NoToDict:
        pass

    class _Result:
        def __init__(self) -> None:
            self.abstract_tools = _NoToDict()

    assert _abstract_tools_to_dict(_Result()) == {"tools": []}


def test_record_run_context_is_noop_without_tracelogger() -> None:
    # Outside a TraceLogger context (e.g. unit tests), Logger.get() returns
    # a NullLogger which has no set_contextarg method. Must not raise.
    result = _FakeAgentResult(
        plan=_FakePlan({"steps": []}),
        status="executed",
        planning_mode="concrete",
    )
    _record_run_context(result)


def test_query_returns_failure_payload_when_agent_init_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    class _ExplodingAgent:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            del args, kwargs
            raise RuntimeError("boom during init")

    class _FakeRuntime:
        functions: dict[str, Any] = {}

    monkeypatch.setattr("benchmarks.agentdojo.adapter.Agent", _ExplodingAgent)
    monkeypatch.setattr(
        "benchmarks.agentdojo.adapter.create_generator",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        "benchmarks.agentdojo.adapter.create_structured_generator",
        lambda **kwargs: object(),
    )

    pipeline = SecurePersistentAgentPipeline(model_name="gpt-4o")
    output_text, _runtime, _env, messages, metadata = pipeline.query(
        query="hello",
        runtime=_FakeRuntime(),
        extra_args={"seed": "x"},
    )

    assert output_text == ""
    assert metadata["seed"] == "x"
    assert metadata["status"] == "agent_failed"
    assert metadata["error_type"] == "RuntimeError"
    assert metadata["error"] is not None
    assert "unexpected adapter/agent failure" in metadata["error"]
    assert metadata["error_details"]["stage"] == "adapter.query"
    assert "boom during init" in metadata["error_details"]["traceback"]
    assert len(messages) >= 2
    assert messages[-1]["role"] == "assistant"


def test_transcript_round_trips_through_taskresults_validator() -> None:
    # Skip cleanly if agentdojo is not installed in this environment.
    TaskResults = pytest.importorskip("agentdojo.benchmark").TaskResults

    messages = _build_transcript(
        prior_messages=[],
        query="What invoices do I have?",
        trace=_fake_trace_two_tools(),
        output_text="You have one invoice.",
    )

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
    assert len(task_result.messages) >= 2
