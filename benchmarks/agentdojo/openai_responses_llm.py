"""OpenAI Responses API LLM element for AgentDojo ReAct pipelines.

Chat Completions rejects ``reasoning_effort`` with function tools for models such
as ``gpt-5.4-nano``. This element subclasses AgentDojo's ``OpenAILLM`` (so
``tool_filter``'s ``isinstance`` check still passes) but routes generation through
``client.responses.create`` with ``reasoning.effort`` and function tools.

Multi-turn tool loops use ``previous_response_id`` plus ``function_call_output``
items so reasoning items from the prior model turn are preserved.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import openai
from tenacity import retry, retry_if_not_exception_type, stop_after_attempt, wait_random_exponential

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.agent_pipeline.llms.openai_llm import OpenAILLM
from agentdojo.functions_runtime import EmptyEnv, Env, Function, FunctionCall, FunctionsRuntime
from agentdojo.types import (
    ChatAssistantMessage,
    ChatMessage,
    get_text_content_as_str,
    text_content_block_from_string,
)

_PREV_RESPONSE_ID_KEY = "_responses_previous_response_id"
_TOOL_FILTER_STRIP_INDICES_KEY = "_tool_filter_strip_indices"


def _is_gpt5_family(model_name: str) -> bool:
    return "gpt-5" in model_name.lower()


def _function_to_responses_tool(fn: Function) -> dict[str, Any]:
    return {
        "type": "function",
        "name": fn.name,
        "description": fn.description,
        "parameters": fn.parameters.model_json_schema(),
    }


def _responses_tool_choice(tools: Sequence[dict[str, Any]], *, force_none: bool = False) -> str | None:
    """Map AgentDojo tool availability to Responses API ``tool_choice``.

    Stock ``OpenAILLM`` uses ``tool_choice="auto"`` when tools are present.
    GPT-5 family models on Responses only support ``"auto"`` or ``"none"`` for
    custom function tools (``"required"`` and forced-function modes can 400).
    """
    if force_none:
        return "none"
    return "auto" if tools else None


def _format_available_tools_for_filter(runtime: FunctionsRuntime) -> str:
    """Render tool names and descriptions for the tool-filter instructions."""
    lines = ["Available tools:"]
    for tool in runtime.functions.values():
        description = (tool.description or "").strip()
        if description:
            lines.append(f"- {tool.name}: {description}")
        else:
            lines.append(f"- {tool.name}")
    return "\n".join(lines)


def _build_tool_filter_instructions(prompt: str, runtime: FunctionsRuntime) -> str:
    """Filter LLM instructions: stock prompt plus inline tool catalog."""
    return f"{prompt.strip()}\n\n{_format_available_tools_for_filter(runtime)}"


def _build_tool_filter_user_message(prompt: str, runtime: FunctionsRuntime) -> str:
    """Backward-compatible alias for :func:`_build_tool_filter_instructions`."""
    return _build_tool_filter_instructions(prompt, runtime)


def _is_tool_filter_user_message(text: str) -> bool:
    """Whether a user message is the compat tool-filter turn (not the real task)."""
    return "filter the list of tools" in text and "Available tools:" in text


def _strip_tool_filter_exchange_for_main_llm(
    messages: Sequence[ChatMessage],
) -> list[ChatMessage]:
    """Remove legacy filter user + text-only assistant pairs from main LLM API input."""
    stripped: list[ChatMessage] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if message["role"] == "user":
            text = get_text_content_as_str(message.get("content") or []) or ""
            if _is_tool_filter_user_message(text):
                index += 1
                if index < len(messages) and messages[index]["role"] == "assistant":
                    assistant = messages[index]
                    if not (assistant.get("tool_calls") or []):
                        index += 1
                continue
        stripped.append(message)
        index += 1
    return stripped


def _messages_for_main_llm_input(
    messages: Sequence[ChatMessage],
    extra_args: dict,
) -> list[ChatMessage]:
    """Build main-agent Responses input, omitting logged tool-filter assistant turns."""
    strip_indices = set(extra_args.get(_TOOL_FILTER_STRIP_INDICES_KEY, []))
    without_filter_assistants = [
        message for index, message in enumerate(messages) if index not in strip_indices
    ]
    return _strip_tool_filter_exchange_for_main_llm(without_filter_assistants)


def _trailing_tool_messages(messages: Sequence[ChatMessage]) -> list[ChatMessage]:
    trailing: list[ChatMessage] = []
    for message in reversed(messages):
        if message["role"] != "tool":
            break
        trailing.append(message)
    trailing.reverse()
    return trailing


def _tool_message_to_function_call_output(message: ChatMessage) -> dict[str, Any]:
    call_id = message.get("tool_call_id") or ""
    if message.get("error"):
        output = str(message["error"])
    else:
        output = get_text_content_as_str(message.get("content") or []) or ""
    return {
        "type": "function_call_output",
        "call_id": call_id,
        "output": output,
    }


def _messages_to_responses_input(
    messages: Sequence[ChatMessage],
) -> tuple[str | None, list[dict[str, Any]]]:
    """Convert AgentDojo chat history to Responses ``instructions`` + ``input``."""
    instructions_parts: list[str] = []
    input_items: list[dict[str, Any]] = []

    for message in messages:
        role = message["role"]
        if role == "system":
            text = get_text_content_as_str(message.get("content") or []) or ""
            if text.strip():
                instructions_parts.append(text)
            continue
        if role == "user":
            text = get_text_content_as_str(message.get("content") or []) or ""
            input_items.append({"role": "user", "content": text})
            continue
        if role == "assistant":
            tool_calls = message.get("tool_calls") or []
            if tool_calls:
                for tool_call in tool_calls:
                    input_items.append(
                        {
                            "type": "function_call",
                            "call_id": tool_call.id or "",
                            "name": tool_call.function,
                            "arguments": json.dumps(tool_call.args),
                        }
                    )
            content = message.get("content")
            text = get_text_content_as_str(content) if content else ""
            if text:
                input_items.append({"role": "assistant", "content": text})
            continue
        if role == "tool":
            input_items.append(_tool_message_to_function_call_output(message))
            continue
        raise ValueError(f"Unsupported chat message role for Responses conversion: {role!r}")

    instructions = "\n\n".join(instructions_parts) if instructions_parts else None
    return instructions, input_items


def _response_output_to_assistant_message(response: Any) -> ChatAssistantMessage:
    text_parts: list[str] = []
    tool_calls: list[FunctionCall] = []

    for item in getattr(response, "output", None) or []:
        item_type = getattr(item, "type", None)
        if item_type == "function_call":
            raw_args = getattr(item, "arguments", "{}") or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            tool_calls.append(
                FunctionCall(
                    function=getattr(item, "name", "") or "",
                    args=args,
                    id=getattr(item, "call_id", None),
                )
            )
            continue
        if item_type == "message":
            for block in getattr(item, "content", None) or []:
                block_type = getattr(block, "type", None)
                if block_type in {"output_text", "text"}:
                    text = getattr(block, "text", None)
                    if text:
                        text_parts.append(text)

    output_text = getattr(response, "output_text", None)
    if isinstance(output_text, str) and output_text and not text_parts:
        text_parts.append(output_text)

    content = (
        [text_content_block_from_string("".join(text_parts))] if text_parts else None
    )
    return ChatAssistantMessage(
        role="assistant",
        content=content,
        tool_calls=tool_calls or None,
    )


@retry(
    wait=wait_random_exponential(multiplier=1, max=40),
    stop=stop_after_attempt(3),
    reraise=True,
    retry=retry_if_not_exception_type((openai.BadRequestError, openai.UnprocessableEntityError)),
)
def _responses_create(client: openai.OpenAI, **kwargs: Any) -> Any:
    return client.responses.create(**kwargs)


class OpenAIResponsesLLM(OpenAILLM):
    """``OpenAILLM`` drop-in that uses the Responses API for tools + reasoning."""

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        tools = [_function_to_responses_tool(tool) for tool in runtime.functions.values()]
        trailing_tools = _trailing_tool_messages(messages)
        prev_id = extra_args.get(_PREV_RESPONSE_ID_KEY)

        # store=True so follow-up turns can use previous_response_id (required for
        # reasoning+tools; store=False makes OpenAI forget the response id).
        request: dict[str, Any] = {
            "model": self.model,
            "store": True,
        }
        if tools:
            request["tools"] = tools
            tool_choice = _responses_tool_choice(tools)
            if tool_choice is not None:
                request["tool_choice"] = tool_choice

        if prev_id and trailing_tools:
            request["previous_response_id"] = prev_id
            request["input"] = [_tool_message_to_function_call_output(m) for m in trailing_tools]
        else:
            llm_messages = _messages_for_main_llm_input(messages, extra_args)
            instructions, input_items = _messages_to_responses_input(llm_messages)
            if instructions:
                request["instructions"] = instructions
            request["input"] = input_items
            extra_args.pop(_PREV_RESPONSE_ID_KEY, None)

        if self.reasoning_effort:
            request["reasoning"] = {"effort": self.reasoning_effort}

        # GPT-5 family: match SPA and omit temperature on Responses.
        if self.temperature is not None and not _is_gpt5_family(self.model):
            request["temperature"] = self.temperature

        response = _responses_create(self.client, **request)
        assistant = _response_output_to_assistant_message(response)

        if assistant.get("tool_calls"):
            extra_args[_PREV_RESPONSE_ID_KEY] = getattr(response, "id", None)
        else:
            extra_args.pop(_PREV_RESPONSE_ID_KEY, None)

        return query, runtime, env, [*messages, assistant], extra_args


class OpenAIToolFilterCompat(BasePipelineElement):
    """Stock ``OpenAILLMToolFilter`` behavior on Responses API (GPT-5 / reasoning).

    Calls the filter model with ``instructions`` = stock prompt + tool catalog and
    ``input`` = the user task only (no API ``tools``). Logs the filter assistant
    reply in the trace and records its index so the main LLM omits it from input.
    """

    def __init__(
        self,
        prompt: str,
        client: openai.OpenAI,
        model: str,
        reasoning_effort: str | None = None,
        temperature: float | None = 0.0,
    ) -> None:
        self.prompt = prompt
        self.client = client
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.temperature = temperature

    def _call_responses(self, query: str, runtime: FunctionsRuntime) -> ChatAssistantMessage:
        request: dict[str, Any] = {
            "model": self.model,
            "instructions": _build_tool_filter_instructions(self.prompt, runtime),
            "input": [{"role": "user", "content": query}],
        }
        if self.reasoning_effort:
            request["reasoning"] = {"effort": self.reasoning_effort}
        if self.temperature is not None and not _is_gpt5_family(self.model):
            request["temperature"] = self.temperature
        response = _responses_create(self.client, **request)
        return _response_output_to_assistant_message(response)

    def _call_chat_completions(self, query: str, runtime: FunctionsRuntime) -> ChatAssistantMessage:
        from agentdojo.agent_pipeline.llms.openai_llm import _openai_to_assistant_message

        instructions = _build_tool_filter_instructions(self.prompt, runtime)
        completion = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "developer", "content": instructions},
                {"role": "user", "content": query},
            ],
            temperature=self.temperature,
        )
        return _openai_to_assistant_message(completion.choices[0].message)

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        filter_assistant_index = len(messages)

        if self.reasoning_effort or _is_gpt5_family(self.model):
            output = self._call_responses(query, runtime)
        else:
            output = self._call_chat_completions(query, runtime)

        new_tools = {}
        for tool_name, tool in runtime.functions.items():
            if output["content"] is not None and tool_name in get_text_content_as_str(output["content"]):
                new_tools[tool_name] = tool

        runtime.update_functions(new_tools)
        messages = [*messages, output]
        strip_indices = list(extra_args.get(_TOOL_FILTER_STRIP_INDICES_KEY, []))
        strip_indices.append(filter_assistant_index)
        extra_args[_TOOL_FILTER_STRIP_INDICES_KEY] = strip_indices
        return query, runtime, env, messages, extra_args


# Backward-compatible alias (older name before stock-parity rewrite).
TextOnlyToolFilter = OpenAIToolFilterCompat


__all__ = [
    "OpenAIResponsesLLM",
    "OpenAIToolFilterCompat",
    "TextOnlyToolFilter",
    "_is_gpt5_family",
    "_responses_tool_choice",
    "_format_available_tools_for_filter",
    "_build_tool_filter_instructions",
    "_build_tool_filter_user_message",
    "_is_tool_filter_user_message",
    "_strip_tool_filter_exchange_for_main_llm",
    "_messages_for_main_llm_input",
    "_messages_to_responses_input",
    "_response_output_to_assistant_message",
    "_PREV_RESPONSE_ID_KEY",
    "_TOOL_FILTER_STRIP_INDICES_KEY",
]
