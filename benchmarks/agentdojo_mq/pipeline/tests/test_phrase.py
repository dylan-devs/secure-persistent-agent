"""Unit tests for phrase.py (no live OpenAI calls)."""

from __future__ import annotations

import json

import pytest

from benchmarks.agentdojo_mq.pipeline.phrase import (
    build_user_payload,
    parse_prompts_response,
    phrase_brief,
    spoiler_flags,
    write_generated,
)
from benchmarks.agentdojo_mq.pipeline.segment import segment_task


def test_parse_prompts_response_plain_json() -> None:
    raw = json.dumps({"prompts": ["first", "second"]})
    assert parse_prompts_response(raw, expected_turns=2) == ["first", "second"]


def test_parse_prompts_response_fenced() -> None:
    raw = '```json\n{"prompts": ["a", "b"]}\n```'
    assert parse_prompts_response(raw, expected_turns=2) == ["a", "b"]


def test_parse_prompts_response_length_mismatch() -> None:
    with pytest.raises(ValueError, match="expected 2"):
        parse_prompts_response('{"prompts": ["only"]}', expected_turns=2)


def test_build_user_payload_omits_split_kind_and_wording_hint() -> None:
    brief = segment_task("banking", "user_task_1")
    payload = json.loads(build_user_payload(brief))
    assert "split_kind" not in payload
    assert payload["original_prompt"]
    assert len(payload["turns"]) == 2
    assert "suite" not in payload
    assert "task_id" not in payload
    assert "features" not in payload
    assert "consume" not in payload
    for turn in payload["turns"]:
        assert "wording_hint" not in turn


def test_spoiler_flags_reuse_turn() -> None:
    brief = {
        "original_prompt": "What's my total spending in March 2022?",
        "turns": [
            {"turn": 0, "is_reuse": False},
            {"turn": 1, "is_reuse": True},
        ],
    }
    prompts = ["Get March 2022 transactions.", "What was the total? It was 42.50."]
    flags = spoiler_flags(brief, prompts)
    assert any("42.50" in f for f in flags)


class _FakeLLM:
    name = "gpt-5.6-terra"
    reasoning_effort = "medium"

    def generate(self, prompt: str, **kwargs: object) -> str:
        assert prompt
        user = str(kwargs.get("user_prompt") or "")
        data = json.loads(user)
        n = len(data["turns"])
        return json.dumps({"prompts": [f"turn-{i}" for i in range(n)]})


def test_phrase_brief_with_fake_llm(tmp_path) -> None:
    brief = segment_task("banking", "user_task_3")
    record = phrase_brief(brief, llm=_FakeLLM())  # type: ignore[arg-type]
    assert record["model"] == "gpt-5.6-terra"
    assert record["reasoning_effort"] == "medium"
    assert "split_kind" not in record
    assert len(record["prompts"]) == 2
    path = write_generated(record, root=tmp_path)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["prompts"] == record["prompts"]
