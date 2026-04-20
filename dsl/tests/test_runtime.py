from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
import pytest

from dsl.errors import DSLValidationError
from dsl.runtime import DSLRuntime
from dsl.types import SecurityLabel
from dsl.tests.helpers import (
    make_config,
    make_linear_lattice,
    make_non_linear_confidentiality_lattice,
    plan_concat_with_qllm_and_display,
    plan_uppercase_display,
)


def _to_printable(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _to_printable(nested) for key, nested in value.items()}
    if isinstance(value, list):
        return [_to_printable(item) for item in value]
    return value


def _pretty_print(label: str, value) -> None:
    print(f"\n{label}:")
    print(json.dumps(_to_printable(value), indent=2, sort_keys=True))


def test_validation_rejects_undefined_variable(runtime: DSLRuntime) -> None:
    plan = {
        "steps": [
            {
                "type": "tool",
                "tool_name": "concat_text",
                "inputs": {"left": {"var": "missing"}, "right": "x"},
                "output": "out",
                "intent": "join strings",
                "output_semantics": "joined text",
            }
        ]
    }
    with pytest.raises(DSLValidationError):
        runtime.run(
            config=make_config(),
            plan=plan,
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )


def test_ifc_failure_blocks_execution(runtime: DSLRuntime) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "public"
    result = runtime.run(
        config=config,
        plan=plan_concat_with_qllm_and_display(),
        query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
    )
    _pretty_print("ifc_failure.outputs", result.outputs)
    _pretty_print("ifc_failure.labels", result.ifc.labels)
    assert result.status == "ifc_failed"
    assert result.ifc.passed is False
    assert result.outputs == {}
    assert result.trace == []


@pytest.mark.parametrize(
    ("lattice", "plan", "display_output"),
    [
        (make_linear_lattice(), plan_concat_with_qllm_and_display(), [[{"summary": "summarize: {'text': 'hello world'}"}]]),
        (make_non_linear_confidentiality_lattice(), plan_uppercase_display(), [[{"text": "HELLO WORLD"}]]),
    ],
)
def test_executes_with_different_lattices_tools_and_plans(
    runtime: DSLRuntime, lattice: dict, plan: dict, display_output: list[list[dict]]
) -> None:
    result = runtime.run(
        config=make_config(lattice=lattice),
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    _pretty_print("executed.outputs", result.outputs)
    _pretty_print("executed.labels", result.ifc.labels)
    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == display_output
    assert len(result.trace) >= 2


def test_runtime_emits_persisted_artifacts_with_schema(runtime: DSLRuntime) -> None:
    config = make_config()
    config["concrete_tool_input_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"left": {"type": "string"}, "right": {"type": "string"}},
            "required": ["left", "right"],
            "additionalProperties": False,
        }
    }
    config["concrete_tool_output_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Joined text output."}},
            "required": ["text"],
            "additionalProperties": False,
        }
    }
    result = runtime.run(
        config=config,
        plan=plan_concat_with_qllm_and_display(),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    persisted = result.outputs["persisted_artifacts"]
    by_output = {row["output_var"]: row for row in persisted}

    assert set(by_output) == {"joined", "summary"}
    assert by_output["joined"]["metadata"]["schema"] == {
        "type": "object",
        "properties": {"text": {"type": "string", "description": "Joined text output."}},
        "required": ["text"],
        "additionalProperties": False,
    }
    assert by_output["summary"]["metadata"]["schema"] == {
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
    }
