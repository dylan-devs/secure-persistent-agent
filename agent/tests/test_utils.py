from __future__ import annotations

import pytest

from agent.utils import parse_json_response


@pytest.mark.parametrize(
    "raw",
    [
        '{"key": "value"}',
        "```json\n{\"key\": \"value\"}\n```",
        "```\n{\"key\": \"value\"}\n```",
    ],
)
def test_parses_json_object(raw: str) -> None:
    assert parse_json_response(raw) == {"key": "value"}


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        ("", "model returned an empty response"),
        ("   \n  ", "model returned an empty response"),
        ("this is not json", "model response is not valid JSON"),
        ("[1, 2, 3]", "model response JSON must be an object"),
        ('"just a string"', "model response JSON must be an object"),
    ],
)
def test_raises_on_invalid_response(raw: str, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        parse_json_response(raw)


def test_nested_json_parses_correctly() -> None:
    result = parse_json_response('{"steps": [{"type": "tool", "tool_name": "search"}]}')
    assert result["steps"][0]["tool_name"] == "search"


def test_uses_first_json_object_when_model_emits_two_concatenated() -> None:
    single = '{"steps": [{"type": "tool", "tool_name": "search_calendar_events"}]}'
    result = parse_json_response(single + single)
    assert result == parse_json_response(single)
