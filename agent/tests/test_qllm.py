from __future__ import annotations

import sys
import types

from agent.generators import OpenAIStructuredLLM
from dsl.types import QLLMConfig


class _FakeCreate:
    def __init__(self) -> None:
        self.last_request: dict[str, object] | None = None

    def __call__(self, **kwargs):
        self.last_request = kwargs
        return types.SimpleNamespace(output_text='{"summary":"ok"}')


def test_openai_structured_llm_uses_schema_and_maps_gpt5_max_tokens(monkeypatch) -> None:
    fake_create = _FakeCreate()
    fake_openai_module = types.ModuleType("openai")

    class _FakeOpenAI:
        def __init__(self, api_key=None):
            self.api_key = api_key
            self.responses = types.SimpleNamespace(create=fake_create)

    fake_openai_module.OpenAI = _FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai_module)

    client = OpenAIStructuredLLM(name="gpt-5.4-mini-2026-03-17", api_key="test-key")
    result = client.generate_structured(
        prompt="summarize",
        inputs=[{"text": "hello"}],
        output_schema={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
        config=QLLMConfig(
            provider="openai",
            model="gpt-5.4-mini-2026-03-17",
            options={"max_tokens": 77},
        ),
    )

    assert result == {"summary": "ok"}
    assert fake_create.last_request is not None
    text = fake_create.last_request["text"]
    assert isinstance(text, dict)
    assert text["format"]["type"] == "json_schema"
    assert "max_tokens" not in fake_create.last_request
    assert "max_completion_tokens" not in fake_create.last_request
    assert fake_create.last_request["max_output_tokens"] == 77
    assert fake_create.last_request["store"] is False
