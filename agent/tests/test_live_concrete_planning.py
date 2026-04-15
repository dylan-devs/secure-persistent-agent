from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent import Agent
from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.models import create_model

from .tool_impls import concat_text, uppercase_text


def _load_concrete_tools() -> ConcreteToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools.json"
    return ConcreteToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


@pytest.mark.live
def test_live_planner_generates_and_executes_concrete_plan() -> None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise AssertionError("OPENAI_API_KEY must be set for required live tests")

    model_name = os.getenv("AGENT_LIVE_MODEL", "gpt-4o-mini")
    model = create_model(name=model_name, provider="openai", temperature=0.0, api_key=api_key)

    concrete_tools = _load_concrete_tools()
    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    )

    result = agent.run(
        "Use tool steps to join 'hello ' and 'world' with concat_text, then uppercase with uppercase_text, and display the final value.",
        max_tokens=700,
    )

    steps = result["plan"]["steps"]
    tool_steps = [step for step in steps if step.get("type") == "tool"]
    assert tool_steps, "expected at least one tool step in generated plan"
    assert set(step["tool_name"] for step in tool_steps).issubset({"concat_text", "uppercase_text"})

    display_output = result["display"]
    assert display_output, "expected at least one display output"
    rendered = json.dumps(display_output).upper()
    assert "HELLO WORLD" in rendered
