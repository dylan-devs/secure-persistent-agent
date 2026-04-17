from __future__ import annotations

import pytest

from dsl.attr_path import parse_attr_path


def test_parse_list_path() -> None:
    assert parse_attr_path(["results", 0, "snippet"]) == ["results", 0, "snippet"]


def test_parse_rejects_string_path() -> None:
    with pytest.raises(ValueError, match="JSON array"):
        parse_attr_path("results.0.snippet")


def test_parse_list_path_rejects_bool() -> None:
    with pytest.raises(ValueError, match="boolean"):
        parse_attr_path(["x", True])  # type: ignore[list-item]


def test_parse_list_path_rejects_empty_string_element() -> None:
    with pytest.raises(ValueError, match="non-empty string"):
        parse_attr_path(["x", "  "])


def test_parse_rejects_empty_list() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        parse_attr_path([])


def test_parse_rejects_wrong_type() -> None:
    with pytest.raises(ValueError, match="JSON array"):
        parse_attr_path(1.5)  # type: ignore[arg-type]
