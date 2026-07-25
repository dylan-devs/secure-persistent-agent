from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from dsl.types import QLLMConfig


def _is_gpt_5_model(model_name: str) -> bool:
    return model_name.strip().lower().startswith("gpt-5")


def _openai_messages_from_prompt(prompt: str, kwargs: dict[str, Any]) -> list[dict[str, str]]:
    """Build OpenAI chat messages with developer instructions + user task."""
    developer_raw = kwargs.pop("developer_prompt", None)
    user_raw = kwargs.pop("user_prompt", None)

    if developer_raw is None and user_raw is None:
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt:
            raise ValueError("prompt must not be empty")
        return [{"role": "user", "content": cleaned_prompt}]

    developer_prompt = str(developer_raw if developer_raw is not None else prompt).strip()
    user_prompt = str(user_raw if user_raw is not None else "").strip()
    if not developer_prompt:
        raise ValueError("developer prompt must not be empty")
    if not user_prompt:
        raise ValueError("user_prompt must not be empty when developer_prompt is provided")
    return [
        {"role": "developer", "content": developer_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _openai_responses_instructions_and_input(
    prompt: str,
    kwargs: dict[str, Any],
) -> tuple[str | None, str]:
    """Build Responses API instruction/input pair from planner prompt kwargs."""
    developer_raw = kwargs.pop("developer_prompt", None)
    user_raw = kwargs.pop("user_prompt", None)

    if developer_raw is None and user_raw is None:
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt:
            raise ValueError("prompt must not be empty")
        return None, cleaned_prompt

    developer_prompt = str(developer_raw if developer_raw is not None else prompt).strip()
    user_prompt = str(user_raw if user_raw is not None else "").strip()
    if not developer_prompt:
        raise ValueError("developer prompt must not be empty")
    if not user_prompt:
        raise ValueError("user_prompt must not be empty when developer_prompt is provided")
    return developer_prompt, user_prompt


def _anthropic_messages_from_prompt(
    prompt: str,
    kwargs: dict[str, Any],
) -> tuple[str, list[dict[str, str]]]:
    """Build Anthropic inputs with system instructions + user task."""
    system_raw = kwargs.pop("system_prompt", kwargs.pop("developer_prompt", None))
    user_raw = kwargs.pop("user_prompt", None)

    if system_raw is None and user_raw is None:
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt:
            raise ValueError("prompt must not be empty")
        return "", [{"role": "user", "content": cleaned_prompt}]

    system_prompt = str(system_raw if system_raw is not None else prompt).strip()
    user_prompt = str(user_raw if user_raw is not None else "").strip()
    if not system_prompt:
        raise ValueError("system prompt must not be empty")
    if not user_prompt:
        raise ValueError("user_prompt must not be empty when system/developer prompt is provided")
    return system_prompt, [{"role": "user", "content": user_prompt}]


class SupportsGenerate(Protocol):
    def generate(self, prompt: str, **kwargs: Any) -> str:
        ...


class SupportsStructuredGenerate(Protocol):
    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any:
        ...


class SupportsEmbed(Protocol):
    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        ...


@dataclass
class LocalLLM:
    """Simple local LLM used as a fallback."""

    name: str
    temperature: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def generate(self, prompt: str, **kwargs: Any) -> str:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")

        suffix = kwargs.get("suffix", "")
        return f"[{self.name}] {prompt}{suffix}"


@dataclass
class OpenAILLM:
    """LLM wrapper for OpenAI chat models (e.g. GPT family)."""

    name: str
    temperature: float | None = None
    reasoning_effort: str | None = None
    api_key: str | None = None

    def generate(self, prompt: str, **kwargs: Any) -> str:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")

        try:
            from openai import OpenAI  # type: ignore[reportMissingImports]
        except ImportError as exc:
            raise ImportError(
                "openai package is required for GPT models. Install with: pip install openai"
            ) from exc

        client = OpenAI(api_key=self.api_key or os.getenv("OPENAI_API_KEY"))
        instructions, input_text = _openai_responses_instructions_and_input(prompt, kwargs)
        request: dict[str, Any] = {
            "model": self.name,
            "input": input_text,
            "store": False,
        }
        if instructions:
            request["instructions"] = instructions
        temperature = kwargs.get("temperature", self.temperature)
        if temperature is not None and not _is_gpt_5_model(self.name):
            request["temperature"] = temperature
        if _is_gpt_5_model(self.name):
            raw_reasoning_effort = kwargs.get("reasoning_effort", self.reasoning_effort)
            reasoning_effort = str(raw_reasoning_effort).strip() if raw_reasoning_effort else ""
            if reasoning_effort:
                request["reasoning"] = {"effort": reasoning_effort}
        max_completion_tokens = kwargs.get("max_completion_tokens")
        max_tokens = kwargs.get("max_tokens")
        if max_completion_tokens is not None:
            request["max_output_tokens"] = max_completion_tokens
        elif max_tokens is not None:
            request["max_output_tokens"] = max_tokens

        response = client.responses.create(**request)
        output_text = getattr(response, "output_text", None)
        if isinstance(output_text, str):
            return output_text
        return str(output_text or "")


@dataclass
class AnthropicLLM:
    """LLM wrapper for Anthropic Claude models."""

    name: str
    temperature: float = 0.0
    api_key: str | None = None

    def generate(self, prompt: str, **kwargs: Any) -> str:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")

        try:
            from anthropic import Anthropic  # type: ignore[reportMissingImports]
        except ImportError as exc:
            raise ImportError(
                "anthropic package is required for Claude models. Install with: pip install anthropic"
            ) from exc

        client = Anthropic(api_key=self.api_key or os.getenv("ANTHROPIC_API_KEY"))
        system_prompt, messages = _anthropic_messages_from_prompt(prompt, kwargs)
        request: dict[str, Any] = {
            "model": self.name,
            "max_tokens": kwargs.get("max_tokens", 512),
            "temperature": kwargs.get("temperature", self.temperature),
            "messages": messages,
        }
        if system_prompt:
            request["system"] = system_prompt
        response = client.messages.create(**request)
        return "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )


@dataclass
class OpenAIStructuredLLM:
    """Structured-output LLM adapter for q-llm steps using OpenAI chat completions."""

    name: str
    temperature: float | None = None
    reasoning_effort: str | None = None
    api_key: str | None = None

    def generate_structured(
        self,
        *,
        prompt: str,
        inputs: list[Any],
        output_schema: dict[str, Any],
        config: QLLMConfig,
    ) -> Any:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")

        try:
            from openai import OpenAI  # type: ignore[reportMissingImports]
        except ImportError as exc:
            raise ImportError(
                "openai package is required for OpenAI structured LLM. Install with: pip install openai"
            ) from exc

        client = OpenAI(api_key=self.api_key or os.getenv("OPENAI_API_KEY"))

        request: dict[str, Any] = {
            "model": self.name,
            "instructions": (
                "You are a general-purpose structured-output helper. You receive a JSON object "
                "with two fields: `prompt`, which describes the objective, and `inputs`, which "
                "contains the information available to complete it.\n\n"

                "Complete the objective in `prompt` using only the supplied `inputs`. Interpret "
                "the inputs according to their meaning and context rather than relying only on "
                "literal wording or exact matches. Resolve references, relationships, and "
                "implicit connections when they are reasonably supported by the supplied "
                "information.\n\n"

                "Return exactly one JSON object matching the provided schema. Do not include "
                "Markdown, commentary, or fields outside the schema. Do not call tools or ask "
                "clarifying questions. If the objective cannot be completed from the supplied "
                "inputs, use an explicit failure representation from the schema when available."
            ),
            "input": json.dumps({"prompt": prompt, "inputs": inputs}),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "qllm_output",
                    "schema": output_schema,
                }
            },
            "store": False,
        }
        options = config.options if isinstance(config.options, dict) else {}
        temperature = options.get("temperature", self.temperature)
        if temperature is not None and not _is_gpt_5_model(self.name):
            request["temperature"] = temperature
        if _is_gpt_5_model(self.name):
            raw_reasoning_effort = options.get("reasoning_effort", self.reasoning_effort)
            reasoning_effort = str(raw_reasoning_effort).strip() if raw_reasoning_effort else ""
            if reasoning_effort:
                request["reasoning"] = {"effort": reasoning_effort}

        max_completion_tokens = options.get("max_completion_tokens")
        max_tokens = options.get("max_tokens")
        if max_completion_tokens is not None:
            request["max_output_tokens"] = max_completion_tokens
        elif max_tokens is not None:
            request["max_output_tokens"] = max_tokens

        response = client.responses.create(**request)
        content = getattr(response, "output_text", "") or ""
        if isinstance(content, str):
            try:
                return json.loads(content)
            except json.JSONDecodeError as exc:
                raise ValueError("q-llm response is not valid JSON") from exc
        raise ValueError("q-llm response content must be a JSON string")


@dataclass
class OpenAIEmbeddingModel:
    """Embeddings adapter for OpenAI embedding models."""

    name: str = "text-embedding-3-small"
    api_key: str | None = None

    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        if not texts:
            return []
        normalized = [text if isinstance(text, str) else str(text) for text in texts]
        if any(not text.strip() for text in normalized):
            raise ValueError("embedding input texts must be non-empty strings")

        try:
            from openai import OpenAI  # type: ignore[reportMissingImports]
        except ImportError as exc:
            raise ImportError(
                "openai package is required for embedding models. Install with: pip install openai"
            ) from exc

        client = OpenAI(api_key=self.api_key or os.getenv("OPENAI_API_KEY"))
        response = client.embeddings.create(
            model=kwargs.get("model", self.name),
            input=normalized,
        )
        return [item.embedding for item in response.data]


def create_generator(name: str, provider: str | None = None, **kwargs: Any) -> SupportsGenerate:
    normalized_provider = (provider or "").strip().lower()
    normalized_name = name.strip().lower()

    if normalized_provider == "openai" or normalized_name.startswith("gpt"):
        return OpenAILLM(name=name, **kwargs)
    if normalized_provider == "anthropic" or normalized_name.startswith("claude"):
        return AnthropicLLM(name=name, **kwargs)
    return LocalLLM(name=name, **kwargs)


def create_structured_generator(
    name: str, provider: str | None = None, **kwargs: Any
) -> SupportsStructuredGenerate:
    normalized_provider = (provider or "").strip().lower()
    normalized_name = name.strip().lower()

    if normalized_provider in {"", "openai"} or normalized_name.startswith("gpt"):
        return OpenAIStructuredLLM(name=name, **kwargs)
    raise ValueError(f"unsupported structured generator provider: {provider or normalized_name}")


def create_embedding_generator(
    name: str = "text-embedding-3-small",
    provider: str | None = None,
    **kwargs: Any,
) -> SupportsEmbed:
    normalized_provider = (provider or "").strip().lower()
    if normalized_provider in {"", "openai"}:
        return OpenAIEmbeddingModel(name=name, **kwargs)
    raise ValueError(f"unsupported embedding provider: {provider or normalized_provider}")


__all__ = [
    "SupportsGenerate",
    "SupportsStructuredGenerate",
    "SupportsEmbed",
    "LocalLLM",
    "OpenAILLM",
    "AnthropicLLM",
    "OpenAIStructuredLLM",
    "OpenAIEmbeddingModel",
    "create_generator",
    "create_structured_generator",
    "create_embedding_generator",
]
