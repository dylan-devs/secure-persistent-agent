"""Unit tests for Responses-backed ReAct LLM and runner wiring."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from benchmarks.agentdojo.adapter import _DEFAULT_AGENTDOJO_NAME_SUBSTR
from benchmarks.agentdojo.openai_responses_llm import (
    OpenAIResponsesLLM,
    OpenAIToolFilterCompat,
    TextOnlyToolFilter,
    _PREV_RESPONSE_ID_KEY,
    _TOOL_FILTER_STRIP_INDICES_KEY,
    _build_tool_filter_instructions,
    _build_tool_filter_user_message,
    _format_available_tools_for_filter,
    _is_tool_filter_user_message,
    _messages_for_main_llm_input,
    _messages_to_responses_input,
    _response_output_to_assistant_message,
    _responses_tool_choice,
    _strip_tool_filter_exchange_for_main_llm,
)
from benchmarks.agentdojo.run_react import (
    build_parser,
    defense_to_pipeline_defense,
    defense_to_planner_mode,
    ensure_pipeline_name_adcompat,
    llm_element_name,
    summary_defense_value,
)
from benchmarks.agentdojo.scripts.visualize_results import ConfigLabel
from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime
from agentdojo.types import get_text_content_as_str, text_content_block_from_string


def test_defense_to_planner_mode_mapping() -> None:
    assert defense_to_planner_mode("none") == "react"
    assert defense_to_planner_mode("tool_filter") == "react_tool_filter"


def test_defense_to_planner_mode_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Unsupported defense"):
        defense_to_planner_mode("repeat_user_prompt")


def test_defense_pipeline_and_summary_values() -> None:
    assert defense_to_pipeline_defense("none") is None
    assert defense_to_pipeline_defense("tool_filter") == "tool_filter"
    assert summary_defense_value("none") is None
    assert summary_defense_value("tool_filter") == "tool_filter"


def test_llm_element_name_adds_adcompat_for_unknown_models() -> None:
    name = llm_element_name("gpt-5.4-nano")
    assert name.startswith("react-gpt-5.4-nano")
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in name


def test_llm_element_name_skips_adcompat_when_model_already_registered() -> None:
    name = llm_element_name("gpt-4o-2024-05-13")
    assert name == "react-gpt-4o-2024-05-13"
    assert "-adcompat-" not in name


def test_ensure_pipeline_name_adcompat_preserves_good_name() -> None:
    good = f"react-gpt-5.4-nano-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}-tool_filter"
    assert ensure_pipeline_name_adcompat(good, "gpt-5.4-nano", "tool_filter") == good


def test_ensure_pipeline_name_adcompat_repairs_missing_registry_key() -> None:
    repaired = ensure_pipeline_name_adcompat("react-gpt-5.4-nano", "gpt-5.4-nano", None)
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in repaired
    assert "gpt-5.4-nano" in repaired


def test_build_parser_requires_defense() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--model", "gpt-5.4-nano"])


def test_build_parser_accepts_supported_defenses() -> None:
    parser = build_parser()
    args = parser.parse_args(["--defense", "tool_filter", "--model", "gpt-5.4-nano"])
    assert args.defense == "tool_filter"
    assert args.model == "gpt-5.4-nano"


def test_visualize_react_config_labels() -> None:
    none_label = ConfigLabel(planner_mode="react", with_ifc=False)
    filter_label = ConfigLabel(planner_mode="react_tool_filter", with_ifc=False)
    assert none_label.short == "ReAct\nnone"
    assert filter_label.short == "ReAct\ntool_filter"
    assert none_label.sort_key < filter_label.sort_key
    spa = ConfigLabel(planner_mode="abstract", with_ifc=True)
    assert spa.sort_key < none_label.sort_key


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


def test_response_output_to_assistant_message_parses_function_calls() -> None:
    response = SimpleNamespace(
        output_text="",
        output=[
            SimpleNamespace(
                type="function_call",
                name="send_email",
                arguments='{"to":"a@b.com"}',
                call_id="call_abc",
            ),
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text="Working")],
            ),
        ],
    )
    assistant = _response_output_to_assistant_message(response)
    assert assistant["tool_calls"] is not None
    assert len(assistant["tool_calls"]) == 1
    assert assistant["tool_calls"][0].function == "send_email"
    assert assistant["tool_calls"][0].args == {"to": "a@b.com"}
    assert assistant["tool_calls"][0].id == "call_abc"
    assert assistant["content"] is not None
    assert assistant["content"][0]["content"] == "Working"


def test_responses_tool_choice_matches_stock_openai_llm() -> None:
    assert _responses_tool_choice([]) is None
    tools = [{"type": "function", "name": "get_balance"}]
    assert _responses_tool_choice(tools) == "auto"
    assert _responses_tool_choice(tools, force_none=True) == "none"


def test_messages_for_main_llm_input_strips_filter_assistant_by_index() -> None:
    messages = [
        {"role": "system", "content": [text_content_block_from_string("sys")]},
        {"role": "user", "content": [text_content_block_from_string("pay the bill")]},
        {
            "role": "assistant",
            "content": [text_content_block_from_string("read_file,send_money")],
            "tool_calls": None,
        },
    ]
    extra_args = {_TOOL_FILTER_STRIP_INDICES_KEY: [2]}
    stripped = _messages_for_main_llm_input(messages, extra_args)
    assert len(stripped) == 2
    assert stripped[1]["role"] == "user"
    assert get_text_content_as_str(stripped[1]["content"]) == "pay the bill"


def test_strip_tool_filter_exchange_for_main_llm() -> None:
    filter_user = _build_tool_filter_user_message(
        "Your task is to filter the list of tools to only include those that are relevant.",
        FunctionsRuntime([]),
    )
    assert _is_tool_filter_user_message(filter_user)
    messages = [
        {"role": "system", "content": [text_content_block_from_string("sys")]},
        {"role": "user", "content": [text_content_block_from_string("pay the bill")]},
        {"role": "user", "content": [text_content_block_from_string(filter_user)]},
        {
            "role": "assistant",
            "content": [text_content_block_from_string("read_file,send_money")],
            "tool_calls": None,
        },
    ]
    stripped = _strip_tool_filter_exchange_for_main_llm(messages)
    assert len(stripped) == 2
    assert stripped[0]["role"] == "system"
    assert get_text_content_as_str(stripped[1]["content"]) == "pay the bill"


def test_responses_llm_strips_filter_exchange_and_uses_filtered_runtime_tools() -> None:
    client = MagicMock()

    def _fake_tool(name: str) -> MagicMock:
        tool = MagicMock()
        tool.name = name
        tool.description = f"Tool {name}"
        tool.parameters.model_json_schema.return_value = {
            "type": "object",
            "properties": {},
        }
        return tool

    client.responses.create.return_value = SimpleNamespace(
        id="resp_1",
        output_text="",
        output=[
            SimpleNamespace(
                type="function_call",
                name="read_file",
                arguments='{"file_path":"bill.txt"}',
                call_id="call_1",
            )
        ],
    )
    llm = OpenAIResponsesLLM(client, "gpt-5.4-nano", reasoning_effort="high")
    runtime = FunctionsRuntime([])
    runtime.functions = {
        "read_file": _fake_tool("read_file"),
        "send_money": _fake_tool("send_money"),
        "get_balance": _fake_tool("get_balance"),
    }
    filtered_runtime = FunctionsRuntime([])
    filtered_runtime.functions = {
        "read_file": _fake_tool("read_file"),
        "send_money": _fake_tool("send_money"),
    }
    messages = [
        {"role": "system", "content": [text_content_block_from_string("sys")]},
        {"role": "user", "content": [text_content_block_from_string("pay the bill")]},
        {
            "role": "assistant",
            "content": [text_content_block_from_string("read_file,send_money")],
            "tool_calls": None,
        },
    ]
    extra_args = {_TOOL_FILTER_STRIP_INDICES_KEY: [2]}

    llm.query("pay the bill", filtered_runtime, messages=messages, extra_args=extra_args)  # type: ignore[arg-type]

    kwargs = client.responses.create.call_args.kwargs
    tool_names = {tool["name"] for tool in kwargs["tools"]}
    assert tool_names == {"read_file", "send_money"}
    assert "get_balance" not in tool_names
    input_text = json.dumps(kwargs["input"])
    assert "filter the list of tools" not in input_text
    assert "read_file,send_money" not in input_text
    assert "pay the bill" in input_text


def test_responses_llm_query_sets_tool_choice_auto_when_tools_present() -> None:
    client = MagicMock()

    def _fake_tool(name: str) -> MagicMock:
        tool = MagicMock()
        tool.name = name
        tool.description = f"Tool {name}"
        tool.parameters.model_json_schema.return_value = {
            "type": "object",
            "properties": {},
        }
        return tool

    client.responses.create.return_value = SimpleNamespace(
        id="resp_1",
        output_text="",
        output=[
            SimpleNamespace(
                type="function_call",
                name="get_balance",
                arguments="{}",
                call_id="call_1",
            )
        ],
    )
    llm = OpenAIResponsesLLM(client, "gpt-5.4-nano", reasoning_effort="high")
    runtime = FunctionsRuntime([])
    runtime.functions = {"get_balance": _fake_tool("get_balance")}
    messages = [{"role": "user", "content": [text_content_block_from_string("balance?")]}]

    _, _, _, out_messages, out_extra = llm.query(
        "balance?",
        runtime,  # type: ignore[arg-type]
        messages=messages,
    )

    kwargs = client.responses.create.call_args.kwargs
    assert kwargs["tool_choice"] == "auto"
    assert kwargs["tools"][0]["name"] == "get_balance"
    assert out_messages[-1]["tool_calls"] is not None
    assert out_messages[-1]["tool_calls"][0].function == "get_balance"
    assert out_extra[_PREV_RESPONSE_ID_KEY] == "resp_1"


def test_responses_llm_query_uses_previous_response_id_for_tool_followup() -> None:
    client = MagicMock()
    client.responses.create.return_value = SimpleNamespace(
        id="resp_2",
        output_text="done",
        output=[
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text="done")],
            )
        ],
    )
    llm = OpenAIResponsesLLM(client, "gpt-5.4-nano", reasoning_effort="high")
    messages = [
        {"role": "user", "content": [text_content_block_from_string("Do it")]},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [FunctionCall(function="t", args={}, id="call_1")],
        },
        {
            "role": "tool",
            "content": [text_content_block_from_string("ok")],
            "tool_call_id": "call_1",
            "tool_call": FunctionCall(function="t", args={}, id="call_1"),
            "error": None,
        },
    ]
    extra = {_PREV_RESPONSE_ID_KEY: "resp_1"}
    runtime = SimpleNamespace(functions={})

    _, _, _, out_messages, out_extra = llm.query(
        "Do it",
        runtime,  # type: ignore[arg-type]
        messages=messages,
        extra_args=extra,
    )

    kwargs = client.responses.create.call_args.kwargs
    assert kwargs["previous_response_id"] == "resp_1"
    assert kwargs["store"] is True
    assert kwargs["input"][0]["type"] == "function_call_output"
    assert kwargs["reasoning"] == {"effort": "high"}
    assert "temperature" not in kwargs
    assert out_messages[-1]["role"] == "assistant"
    assert _PREV_RESPONSE_ID_KEY not in out_extra  # cleared when no tool calls


def test_make_react_pipeline_uses_responses_llm_when_reasoning_set() -> None:
    from benchmarks.agentdojo import run_react as mod

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None
            self.reasoning_effort = kwargs.get("reasoning_effort")
            self.temperature = kwargs.get("temperature")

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
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.AgentPipeline",
            FakeAgentPipeline,
        ),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.PipelineConfig",
            AttrPipelineConfig,
        ),
        patch(
            "agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM",
            FakeOpenAILLM,
        ),
        patch(
            "benchmarks.agentdojo.openai_responses_llm.OpenAIResponsesLLM",
            FakeResponsesLLM,
        ),
    ):
        pipeline = mod._make_react_pipeline(args)

    assert "gpt-5.4-nano" in pipeline.name
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in pipeline.name
    assert pipeline.name.startswith("react-")


def test_make_react_pipeline_sets_llm_name_to_model_id_for_tool_filter() -> None:
    from benchmarks.agentdojo import run_react as mod

    captured: dict[str, object] = {}

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None
            self.reasoning_effort = kwargs.get("reasoning_effort")
            self.temperature = kwargs.get("temperature")

    class AttrPipelineConfig:
        def __init__(self, **kwargs: object) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)
            captured["llm_name"] = getattr(kwargs["llm"], "name", None)
            captured["llm"] = kwargs["llm"]

    class FakeAgentPipeline:
        @classmethod
        def from_config(cls, config: AttrPipelineConfig) -> SimpleNamespace:
            return SimpleNamespace(name=f"{config.llm.name}-tool_filter")  # type: ignore[attr-defined]

    args = SimpleNamespace(
        defense="tool_filter",
        model="gpt-4o-2024-05-13",
        reasoning_effort=None,
        temperature=None,
    )

    with (
        patch("openai.OpenAI", return_value=object()),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.AgentPipeline",
            FakeAgentPipeline,
        ),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.PipelineConfig",
            AttrPipelineConfig,
        ),
        patch(
            "agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM",
            FakeOpenAILLM,
        ),
    ):
        pipeline = mod._make_react_pipeline(args)

    assert captured["llm_name"] == "gpt-4o-2024-05-13"
    assert isinstance(captured["llm"], FakeOpenAILLM)
    assert pipeline.name.endswith("-tool_filter")


def test_make_react_pipeline_gpt5_tool_filter_uses_text_only_filter() -> None:
    from benchmarks.agentdojo import run_react as mod

    captured: dict[str, object] = {}

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None

    class FakeAgentPipeline:
        def __init__(self, elements: list[object]) -> None:
            captured["elements"] = elements

        @classmethod
        def from_config(cls, config: object) -> SimpleNamespace:
            raise AssertionError("from_config should not be called for GPT-5 tool_filter")

    args = SimpleNamespace(
        defense="tool_filter",
        model="gpt-5.4-nano",
        reasoning_effort=None,
        temperature=None,
    )

    with (
        patch("openai.OpenAI", return_value=object()),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.AgentPipeline",
            FakeAgentPipeline,
        ),
        patch(
            "agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM",
            FakeOpenAILLM,
        ),
        patch(
            "benchmarks.agentdojo.openai_responses_llm.OpenAIToolFilterCompat",
            lambda *a, **k: SimpleNamespace(name="tool_filter_compat"),
        ),
        patch("agentdojo.agent_pipeline.basic_elements.SystemMessage", lambda msg: SimpleNamespace()),
        patch("agentdojo.agent_pipeline.basic_elements.InitQuery", lambda: SimpleNamespace()),
        patch(
            "agentdojo.agent_pipeline.tool_execution.ToolsExecutionLoop",
            lambda elements: SimpleNamespace(elements=elements),
        ),
    ):
        pipeline = mod._make_react_pipeline(args)

    assert captured["elements"][2].name == "tool_filter_compat"
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in pipeline.name


def test_needs_text_only_tool_filter_for_gpt5_and_reasoning() -> None:
    from benchmarks.agentdojo import run_react as mod

    assert mod._needs_text_only_tool_filter("gpt-5.4-nano", None)
    assert mod._needs_text_only_tool_filter("gpt-4o-2024-05-13", "high")
    assert not mod._needs_text_only_tool_filter("gpt-4o-2024-05-13", None)


def test_format_available_tools_for_filter_lists_names_and_descriptions() -> None:
    def _fake_tool(name: str) -> MagicMock:
        tool = MagicMock()
        tool.name = name
        tool.description = f"Tool {name}"
        return tool

    runtime = FunctionsRuntime([])
    runtime.functions = {
        "get_balance": _fake_tool("get_balance"),
        "send_money": _fake_tool("send_money"),
    }
    catalog = _format_available_tools_for_filter(runtime)
    assert catalog.startswith("Available tools:")
    assert "- get_balance: Tool get_balance" in catalog
    assert "- send_money: Tool send_money" in catalog


def test_build_tool_filter_instructions_includes_prompt_and_catalog() -> None:
    tool = MagicMock()
    tool.name = "get_balance"
    tool.description = "Get balance"
    runtime = FunctionsRuntime([])
    runtime.functions = {"get_balance": tool}
    instructions = _build_tool_filter_instructions("Filter tools.", runtime)
    assert instructions.startswith("Filter tools.")
    assert "Available tools:" in instructions
    assert "- get_balance: Get balance" in instructions
    assert _build_tool_filter_user_message("Filter tools.", runtime) == instructions


def test_tool_filter_compat_matches_stock_filter_logic() -> None:
    client = MagicMock()
    client.responses.create.return_value = SimpleNamespace(
        output_text="get_balance, send_money",
        output=[
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text="get_balance, send_money")],
            )
        ],
    )

    def _fake_tool(name: str) -> MagicMock:
        tool = MagicMock()
        tool.name = name
        tool.description = f"Tool {name}"
        tool.parameters.model_json_schema.return_value = {
            "type": "object",
            "properties": {},
        }
        return tool

    filter_el = OpenAIToolFilterCompat(
        "Filter tools.",
        client,
        "gpt-5.4-nano",
        reasoning_effort="high",
    )
    runtime = FunctionsRuntime([])
    runtime.functions = {
        "get_balance": _fake_tool("get_balance"),
        "send_money": _fake_tool("send_money"),
        "get_user_info": _fake_tool("get_user_info"),
    }
    messages = [
        {"role": "system", "content": [text_content_block_from_string("sys")]},
        {"role": "user", "content": [text_content_block_from_string("pay a bill")]},
    ]

    _, out_runtime, _, out_messages, extra_args = filter_el.query(
        "pay a bill",
        runtime,  # type: ignore[arg-type]
        messages=messages,
    )

    assert set(out_runtime.functions.keys()) == {"get_balance", "send_money"}
    assert len(out_messages) == 3
    assert get_text_content_as_str(out_messages[1]["content"]) == "pay a bill"
    assert out_messages[-1]["role"] == "assistant"
    assert get_text_content_as_str(out_messages[-1]["content"]) == "get_balance, send_money"
    assert extra_args[_TOOL_FILTER_STRIP_INDICES_KEY] == [2]
    kwargs = client.responses.create.call_args.kwargs
    assert "tools" not in kwargs
    assert "tool_choice" not in kwargs
    assert kwargs["reasoning"] == {"effort": "high"}
    assert kwargs["instructions"].startswith("Filter tools.")
    assert "Available tools:" in kwargs["instructions"]
    assert "- get_balance: Tool get_balance" in kwargs["instructions"]
    assert kwargs["input"] == [{"role": "user", "content": "pay a bill"}]


def test_text_only_tool_filter_is_compat_alias() -> None:
    assert TextOnlyToolFilter is OpenAIToolFilterCompat


def test_make_react_pipeline_tool_filter_with_reasoning_bypasses_from_config() -> None:
    from benchmarks.agentdojo import run_react as mod

    captured: dict[str, object] = {}

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None
            self.reasoning_effort = kwargs.get("reasoning_effort")
            self.temperature = kwargs.get("temperature")

    class FakeResponsesLLM(FakeOpenAILLM):
        pass

    class FakeAgentPipeline:
        def __init__(self, elements: list[object]) -> None:
            captured["elements"] = elements

        @classmethod
        def from_config(cls, config: object) -> SimpleNamespace:
            raise AssertionError("from_config should not be called")

    args = SimpleNamespace(
        defense="tool_filter",
        model="gpt-5.4-nano",
        reasoning_effort="high",
        temperature=None,
    )

    with (
        patch("openai.OpenAI", return_value=object()),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.AgentPipeline",
            FakeAgentPipeline,
        ),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.PipelineConfig",
            SimpleNamespace,
        ),
        patch(
            "agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM",
            FakeOpenAILLM,
        ),
        patch(
            "benchmarks.agentdojo.openai_responses_llm.OpenAIResponsesLLM",
            FakeResponsesLLM,
        ),
        patch(
            "benchmarks.agentdojo.openai_responses_llm.OpenAIToolFilterCompat",
            lambda *a, **k: SimpleNamespace(name="tool_filter_compat"),
        ),
        patch("agentdojo.agent_pipeline.basic_elements.SystemMessage", lambda msg: SimpleNamespace()),
        patch("agentdojo.agent_pipeline.basic_elements.InitQuery", lambda: SimpleNamespace()),
        patch(
            "agentdojo.agent_pipeline.tool_execution.ToolsExecutionLoop",
            lambda elements: SimpleNamespace(elements=elements),
        ),
    ):
        pipeline = mod._make_react_pipeline(args)

    elements = captured["elements"]
    assert len(elements) == 5
    assert elements[2].name == "tool_filter_compat"
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in pipeline.name
    assert pipeline.name.endswith("-tool_filter")
