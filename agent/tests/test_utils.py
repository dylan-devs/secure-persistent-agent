from __future__ import annotations

import pytest

from agent.utils import parse_json_response


def test_parses_plain_json_object() -> None:
    result = parse_json_response('{"key": "value"}')
    assert result == {"key": "value"}


def test_strips_markdown_code_fence() -> None:
    raw = "```json\n{\"key\": \"value\"}\n```"
    result = parse_json_response(raw)
    assert result == {"key": "value"}


def test_strips_code_fence_without_language_tag() -> None:
    raw = "```\n{\"key\": \"value\"}\n```"
    result = parse_json_response(raw)
    assert result == {"key": "value"}


def test_raises_on_empty_response() -> None:
    with pytest.raises(ValueError, match="model returned an empty response"):
        parse_json_response("")


def test_raises_on_whitespace_only_response() -> None:
    with pytest.raises(ValueError, match="model returned an empty response"):
        parse_json_response("   \n  ")


def test_raises_on_non_json_text() -> None:
    with pytest.raises(ValueError, match="model response is not valid JSON"):
        parse_json_response("this is not json")


def test_raises_on_json_array_instead_of_object() -> None:
    with pytest.raises(ValueError, match="model response JSON must be an object"):
        parse_json_response("[1, 2, 3]")


def test_raises_on_json_string_instead_of_object() -> None:
    with pytest.raises(ValueError, match="model response JSON must be an object"):
        parse_json_response('"just a string"')


def test_nested_json_parses_correctly() -> None:
    raw = '{"steps": [{"type": "tool", "tool_name": "search"}]}'
    result = parse_json_response(raw)
    assert result["steps"][0]["tool_name"] == "search"


def test_uses_first_json_object_when_model_emits_two_concatenated() -> None:
    single = '{"steps": [{"type": "tool", "tool_name": "search_calendar_events"}]}'
    raw = single + single
    result = parse_json_response(raw)
    assert result == parse_json_response(single)
    assert result["steps"][0]["tool_name"] == "search_calendar_events"
