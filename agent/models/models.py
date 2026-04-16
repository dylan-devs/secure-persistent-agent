from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol


class SupportsGenerate(Protocol):
    def generate(self, prompt: str, **kwargs: Any) -> str:
        ...


@dataclass
class LocalModel:
    """Simple local model used as a fallback."""

    name: str
    temperature: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def generate(self, prompt: str, **kwargs: Any) -> str:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")

        suffix = kwargs.get("suffix", "")
        return f"[{self.name}] {prompt}{suffix}"


@dataclass
class OpenAIModel:
    """Model wrapper for OpenAI chat models (e.g. GPT family)."""

    name: str
    temperature: float | None = None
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
        request: dict[str, Any] = {
            "model": self.name,
            "messages": [{"role": "user", "content": prompt}],
        }
        temperature = kwargs.get("temperature", self.temperature)
        if temperature is not None:
            request["temperature"] = temperature
        max_completion_tokens = kwargs.get("max_completion_tokens")
        max_tokens = kwargs.get("max_tokens")
        if max_completion_tokens is not None:
            request["max_completion_tokens"] = max_completion_tokens
        elif max_tokens is not None:
            # GPT-5 family expects max_completion_tokens instead of max_tokens.
            if self.name.strip().lower().startswith("gpt-5"):
                request["max_completion_tokens"] = max_tokens
            else:
                request["max_tokens"] = max_tokens

        response = client.chat.completions.create(**request)
        return response.choices[0].message.content or ""


@dataclass
class AnthropicModel:
    """Model wrapper for Anthropic Claude models."""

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
        response = client.messages.create(
            model=self.name,
            max_tokens=kwargs.get("max_tokens", 512),
            temperature=kwargs.get("temperature", self.temperature),
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )


def create_model(name: str, provider: str | None = None, **kwargs: Any) -> SupportsGenerate:
    """
    Create a model instance from provider + model name.

    - provider="openai" or model names starting with "gpt" -> OpenAIModel
    - provider="anthropic" or model names starting with "claude" -> AnthropicModel
    - otherwise -> LocalModel
    """
    normalized_provider = (provider or "").strip().lower()
    normalized_name = name.strip().lower()

    if normalized_provider == "openai" or normalized_name.startswith("gpt"):
        return OpenAIModel(name=name, **kwargs)
    if normalized_provider == "anthropic" or normalized_name.startswith("claude"):
        return AnthropicModel(name=name, **kwargs)
    return LocalModel(name=name, **kwargs)


__all__ = [
    "SupportsGenerate",
    "LocalModel",
    "OpenAIModel",
    "AnthropicModel",
    "create_model",
]
