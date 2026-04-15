from __future__ import annotations

import pytest

from agent.execution import AgentExecutor
from agent.persistence import InMemoryPersistence
from dsl.errors import DSLConfigError

from .tool_impls import concat_text


def test_execution_retrieve_tool_and_display_flow() -> None:
    persistence = InMemoryPersistence()
    persistence.put("seed_left", "hello ")
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=persistence,
    )
    steps = [
        {"type": "retrieve", "artifact_id": "seed_left", "output": "left"},
        {
            "type": "tool",
            "tool_name": "concat_text",
            "inputs": {"left": {"var": "left"}, "right": "world"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        },
        {"type": "display", "items": [{"var": "joined"}]},
    ]

    result = executor.execute(steps)

    assert result.variables["joined"] == {"text": "hello world"}
    assert result.display_outputs == [[{"text": "hello world"}]]
    assert persistence.get("joined").value == {"text": "hello world"}


def test_execution_missing_tool_raises_config_error() -> None:
    executor = AgentExecutor(
        tools={},
        persistence=InMemoryPersistence(),
    )
    steps = [
        {
            "type": "tool",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        }
    ]

    with pytest.raises(DSLConfigError):
        executor.execute(steps)


def test_execution_missing_retrieve_artifact_raises_key_error() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
    )
    steps = [{"type": "retrieve", "artifact_id": "missing", "output": "left"}]

    with pytest.raises(KeyError):
        executor.execute(steps)
