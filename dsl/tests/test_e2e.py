from __future__ import annotations

import pytest

from dsl.errors import IFCVerificationError, DSLValidationError
from dsl.runtime import DSLRuntime
from dsl.types import SecurityLabel
from dsl.tests.helpers import (
    make_config,
    plan_concat_with_qllm_and_display,
    plan_uppercase_display,
)


def test_e2e_happy_path_executes_retrieve_tool_qllm_and_display(runtime: DSLRuntime) -> None:
    result = runtime.run(
        config=make_config(),
        plan=plan_concat_with_qllm_and_display(),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"summary": "summarize: {'text': 'hello world'}"}]]
    assert "joined" in result.outputs["variables"]
    assert "summary" in result.outputs["variables"]


def test_e2e_ifc_violation_raises_ifc_verification_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "public"

    with pytest.raises(IFCVerificationError) as exc_info:
        runtime.run(
            config=config,
            plan=plan_concat_with_qllm_and_display(),
            query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
        )

    assert "IFC verification failed" in str(exc_info.value)
    assert exc_info.value.violations


def test_e2e_validation_error_stops_before_ifc_and_execution(runtime: DSLRuntime) -> None:
    invalid_plan = {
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
            plan=invalid_plan,
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )


def test_e2e_control_flow_condition_and_loop(runtime: DSLRuntime) -> None:
    config = make_config()
    config["references"]["artifact_list"] = {
        "value": ["alpha", "beta"],
        "label": {"confidentiality": "public", "integrity": "trusted"},
        "abstract_metadata": {"intent": "loop seed"},
    }
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
            {
                "type": "condition",
                "predicate": {
                    "op": "eq",
                    "left": {"var": "seed"},
                    "right": {"left": "hello ", "right": "world"},
                },
                "true_branch": [
                    {"type": "retrieve", "artifact_id": "artifact_list", "output": "items"},
                    {
                        "type": "loop",
                        "collection": {"var": "items"},
                        "item_var": "item",
                        "body": [
                            {
                                "type": "tool",
                                "tool_name": "concat_text",
                                "inputs": {"left": {"var": "item"}, "right": "!"},
                                "output": "decorated",
                                "intent": "decorate loop item",
                                "output_semantics": "decorated text",
                            },
                            {"type": "display", "items": [{"var": "decorated"}]},
                        ],
                    },
                ],
                "false_branch": [{"type": "display", "items": ["unexpected false branch"]}],
            },
        ]
    }

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"text": "alpha!"}], [{"text": "beta!"}]]
    assert any(step.get("type") == "condition" for step in result.trace)
    assert any(step.get("type") == "loop" and step.get("iterations") == 2 for step in result.trace)


def test_e2e_tool_registry_swap_changes_runtime_behavior(runtime: DSLRuntime) -> None:
    config = make_config(
        tool_registry={
            "concat_text": "dsl.tests.tool_impls:concat_text",
            "uppercase_text": "dsl.tests.tool_impls:uppercase_text",
        }
    )

    result = runtime.run(
        config=config,
        plan=plan_uppercase_display(),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"text": "HELLO WORLD"}]]
