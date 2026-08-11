from __future__ import annotations

import sys
import types

from agent.generators import OpenAILLM


class _FakeCreate:
    def __init__(self) -> None:
        self.last_request = None

    def __call__(self, **kwargs):
        self.last_request = kwargs
        return types.SimpleNamespace(output_text="ok")


def test_openai_model_maps_max_tokens_to_max_completion_tokens_for_gpt5(monkeypatch) -> None:
    fake_create = _FakeCreate()
    fake_openai_module = types.ModuleType("openai")

    class _FakeOpenAI:
        def __init__(self, api_key=None):
            self.api_key = api_key
            self.responses = types.SimpleNamespace(create=fake_create)

    fake_openai_module.OpenAI = _FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai_module)

    model = OpenAILLM(name="gpt-5.4-mini-2026-03-17", api_key="test-key")
    model.generate("hello", max_tokens=123)

    assert fake_create.last_request is not None
    assert "max_tokens" not in fake_create.last_request
    assert "max_completion_tokens" not in fake_create.last_request
    assert fake_create.last_request["max_output_tokens"] == 123
    assert fake_create.last_request["store"] is False
    assert "temperature" not in fake_create.last_request
    assert "reasoning" not in fake_create.last_request


def test_openai_model_allows_overriding_reasoning_effort_for_gpt5(monkeypatch) -> None:
    fake_create = _FakeCreate()
    fake_openai_module = types.ModuleType("openai")

    class _FakeOpenAI:
        def __init__(self, api_key=None):
            self.api_key = api_key
            self.responses = types.SimpleNamespace(create=fake_create)

    fake_openai_module.OpenAI = _FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", fake_openai_module)

    model = OpenAILLM(name="gpt-5.4-mini-2026-03-17", api_key="test-key")
    model.generate("hello", reasoning_effort="high")

    assert fake_create.last_request is not None
    assert fake_create.last_request["reasoning"] == {"effort": "high"}
