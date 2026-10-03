"""Unit tests for Responses-backed ReAct LLM and runner wiring."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from agentdojo.functions_runtime import FunctionCall
from agentdojo.types import text_content_block_from_string

from benchmarks.agentdojo.adapter import _DEFAULT_AGENTDOJO_NAME_SUBSTR
from benchmarks.agentdojo.openai_responses_llm import _messages_to_responses_input
from benchmarks.agentdojo.run_react import defense_to_planner_mode


def test_defense_to_planner_mode_mapping() -> None:
    assert defense_to_planner_mode("none") == "react"
    assert defense_to_planner_mode("tool_filter") == "react_tool_filter"


def test_messages_to_responses_input_system_user_and_tools() -> None:
    messages = [
        {"role": "system", "content": [text_content_block_from_string("You are helpful.")]},
        {"role": "user", "content": [text_content_block_from_string("Hi")]},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [FunctionCall(function="get_x", args={"a": 1}, id="call_1")],
        },
        {
            "role": "tool",
            "content": [text_content_block_from_string("42")],
            "tool_call_id": "call_1",
            "tool_call": FunctionCall(function="get_x", args={"a": 1}, id="call_1"),
            "error": None,
        },
    ]
    instructions, items = _messages_to_responses_input(messages)
    assert instructions == "You are helpful."
    assert items[0] == {"role": "user", "content": "Hi"}
    assert items[1]["type"] == "function_call"
    assert items[1]["call_id"] == "call_1"
    assert items[2] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": "42",
    }


def test_make_react_pipeline_uses_responses_llm_when_reasoning_set() -> None:
    from benchmarks.agentdojo import run_react as mod

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None

    class FakeResponsesLLM(FakeOpenAILLM):
        pass

    class AttrPipelineConfig:
        def __init__(self, **kwargs: object) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class FakeAgentPipeline:
        @classmethod
        def from_config(cls, config: AttrPipelineConfig) -> SimpleNamespace:
            return SimpleNamespace(name=getattr(config.llm, "name", None))

    args = SimpleNamespace(
        defense="none",
        model="gpt-5.4-nano",
        reasoning_effort="high",
        temperature=None,
    )

    with (
        patch("openai.OpenAI", return_value=object()),
        patch("agentdojo.agent_pipeline.agent_pipeline.AgentPipeline", FakeAgentPipeline),
        patch("agentdojo.agent_pipeline.agent_pipeline.PipelineConfig", AttrPipelineConfig),
        patch("agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM", FakeOpenAILLM),
        patch("benchmarks.agentdojo.openai_responses_llm.OpenAIResponsesLLM", FakeResponsesLLM),
    ):
        pipeline = mod._make_react_pipeline(args)

    assert "gpt-5.4-nano" in pipeline.name
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in pipeline.name
    assert pipeline.name.startswith("react-")
