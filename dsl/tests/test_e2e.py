from __future__ import annotations

from dsl.runtime import DSLRuntime
from dsl.types import SecurityLabel
from dsl.tests.helpers import make_config, plan_concat_with_qllm_and_display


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
