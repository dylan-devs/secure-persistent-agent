from __future__ import annotations

from pydantic import BaseModel

from jsonschema.validators import validator_for

from benchmarks.agentdojo.adapter import (
    _functions_to_tool_set,
    _normalize_tool_result,
    _trace_to_agentdojo_tool_calls,
)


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
