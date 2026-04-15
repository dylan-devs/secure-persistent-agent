from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent import Agent
from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.models import LocalModel

from .tool_impls import concat_text, uppercase_text


def _load_concrete_tools() -> ConcreteToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools.json"
    return ConcreteToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


def test_agent_requires_concrete_tool_implementations_for_all_tools() -> None:
    concrete_tools = _load_concrete_tools()

    with pytest.raises(ValueError, match="missing tool implementations"):
        Agent(
            model=LocalModel(name="local"),
            concrete_tools=concrete_tools,
            tool_implementations={"concat_text": concat_text},
        )


def test_agent_rejects_non_concrete_mode() -> None:
    concrete_tools = _load_concrete_tools()
    with pytest.raises(ValueError, match="only concrete_only mode"):
        Agent(
            model=LocalModel(name="local"),
            concrete_tools=concrete_tools,
            tool_implementations={
                "concat_text": concat_text,
                "uppercase_text": uppercase_text,
            },
            mode="abstract_only",
        )


def test_agent_invalid_model_output_raises_value_error() -> None:
    concrete_tools = _load_concrete_tools()
    model = LocalModel(name="local")
    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    )

    with pytest.raises(ValueError, match="model response is not valid JSON"):
        agent.plan("turn hello world into uppercase")
