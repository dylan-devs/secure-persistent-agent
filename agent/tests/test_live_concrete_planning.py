from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agent import Agent
from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.generators import create_generator

from .live_report_helpers import LiveQueryReportBlock, write_live_planner_run_report
from .tool_impls import concat_text, uppercase_text


def _load_concrete_tools() -> ConcreteToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools.json"
    return ConcreteToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


def _iter_plan_steps(steps: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for step in steps:
        yield step
        step_type = step.get("type")
        if step_type == "condition":
            yield from _iter_plan_steps(list(step.get("true_branch") or []))
            yield from _iter_plan_steps(list(step.get("false_branch") or []))
        elif step_type == "loop":
            yield from _iter_plan_steps(list(step.get("body") or []))


@pytest.mark.live
def test_live_planner_generates_and_executes_concrete_plan() -> None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise AssertionError("OPENAI_API_KEY must be set for required live tests")

    model_name = os.getenv("AGENT_LIVE_MODEL", "gpt-5.4-nano")
    model = create_generator(name=model_name, provider="openai", api_key=api_key)

    concrete_tools = _load_concrete_tools()
    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    )

    query = "Join 'hello ' and 'world', then uppercase the result, and display the final value."
    result = agent.run(query, max_tokens=700)

    write_live_planner_run_report(
        default_filename="agent-live-concrete-planning-report.md",
        title="Live Concrete Planning Report",
        model_name=model_name,
        blocks=[
            LiveQueryReportBlock(
                query=query,
                result=result,
                include_variables_and_trace=True,
            ),
        ],
        final_labeled_persistence=agent.persistence.to_reference_payload(),
    )

    steps = result["plan"]["steps"]
    tool_steps = [step for step in steps if step.get("type") == "tool"]
    assert tool_steps, "expected at least one tool step in generated plan"
    assert set(step["tool_name"] for step in tool_steps).issubset({"concat_text", "uppercase_text"})

    display_output = result["display"]
    assert display_output, "expected at least one display output"
    rendered = json.dumps(display_output).upper()
    assert "HELLO WORLD" in rendered


@pytest.mark.live
def test_live_multi_query_reuses_persisted_artifact() -> None:
    """First run persists tool output; second run should plan retrieve + further tools, not redo the first tool."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise AssertionError("OPENAI_API_KEY must be set for required live tests")

    model_name = os.getenv("AGENT_LIVE_MODEL", "gpt-5.4-nano")
    model = create_generator(name=model_name, provider="openai", api_key=api_key)

    concrete_tools = _load_concrete_tools()
    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    )

    query_one = (
        "Use concat_text to join the strings 'hello ' and 'world'. "
        "Then display the joined result. Do not call uppercase_text yet."
    )
    result_one = agent.run(query_one, max_tokens=900)

    persistence_after_one = agent.persistence.to_reference_payload()
    assert persistence_after_one, "expected first query to persist at least one artifact"

    refs_after_one = {row["reference"] for row in agent.persistence.artifacts_for_planner()}
    assert refs_after_one, "expected planner-visible artifact references after query one"

    tool_names_q1 = {
        s["tool_name"]
        for s in _iter_plan_steps(result_one["plan"]["steps"])
        if s.get("type") == "tool"
    }
    assert "concat_text" in tool_names_q1, "query one should use concat_text"

    query_two = (
        "For this follow-up, do not call concat_text again. "
        "Retrieve the persisted concatenated/joined text from the prior run using the correct "
        "artifact reference from the persisted-artifacts list, uppercase it with uppercase_text, "
        "and display the final uppercased text."
    )
    result_two = agent.run(query_two, max_tokens=900)

    persistence_after_two = agent.persistence.to_reference_payload()
    write_live_planner_run_report(
        default_filename="agent-live-concrete-multi-query-report.md",
        title="Live Multi-Query Concrete Planning Report",
        model_name=model_name,
        blocks=[
            LiveQueryReportBlock(
                query=query_one,
                result=result_one,
                persistence_after=persistence_after_one,
            ),
            LiveQueryReportBlock(
                query=query_two,
                result=result_two,
                persistence_after=persistence_after_two,
            ),
        ],
    )

    retrieve_steps = [
        s for s in _iter_plan_steps(result_two["plan"]["steps"]) if s.get("type") == "retrieve"
    ]
    assert retrieve_steps, "second plan should include at least one retrieve step"
    for step in retrieve_steps:
        aid = str(step.get("artifact_id", "")).strip()
        assert aid in refs_after_one, (
            f"retrieve artifact_id {aid!r} must reference an artifact from after query one; "
            f"valid: {sorted(refs_after_one)}"
        )

    tool_names_q2 = {
        s["tool_name"]
        for s in _iter_plan_steps(result_two["plan"]["steps"])
        if s.get("type") == "tool"
    }
    assert "uppercase_text" in tool_names_q2, "query two should use uppercase_text"
    assert "concat_text" not in tool_names_q2, "query two should reuse persisted join via retrieve, not concat again"

    display_two = result_two["display"]
    assert display_two, "expected display output from second run"
    assert "HELLO WORLD" in json.dumps(display_two).upper()
