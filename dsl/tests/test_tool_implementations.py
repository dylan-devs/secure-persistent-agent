from __future__ import annotations

from dsl.runtime import DSLRuntime
from dsl.types import SecurityLabel
from dsl.tests.helpers import make_config, plan_concat_with_qllm_and_display, plan_uppercase_display


def test_runtime_uses_registered_alt_concat_implementation(runtime: DSLRuntime) -> None:
    config = make_config(
        tool_registry={
            "concat_text": "dsl.tests.tool_impls:concat_text",
            "uppercase_text": "dsl.tests.tool_impls:uppercase_text",
        }
    )
    plan = plan_concat_with_qllm_and_display()

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["variables"]["joined"] == {"text": "hello world"}


def test_runtime_uses_registered_alt_uppercase_implementation(runtime: DSLRuntime) -> None:
    config = make_config(
        tool_registry={
            "concat_text": "dsl.tests.tool_impls:concat_text",
            "uppercase_text": "dsl.tests.tool_impls:uppercase_text",
        }
    )
    plan = plan_uppercase_display()

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"text": "HELLO WORLD"}]]
