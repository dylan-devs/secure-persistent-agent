from __future__ import annotations

import pytest

from dsl.errors import DSLExecutionError
from dsl.executor import _resolve_attr_ref


def test_attr_path_indexes_into_list() -> None:
    variables = {"hits": {"results": [{"title": "A", "snippet": "one"}, {"title": "B", "snippet": "two"}]}}
    assert _resolve_attr_ref({"var": "hits", "path": ["results", 0, "snippet"]}, variables) == "one"
    assert _resolve_attr_ref({"var": "hits", "path": ["results", 1, "title"]}, variables) == "B"


def test_attr_path_negative_list_index() -> None:
    variables = {"xs": [10, 20, 30]}
    assert _resolve_attr_ref({"var": "xs", "path": [-1]}, variables) == 30


def test_attr_path_dict_key_string_zero() -> None:
    variables = {"m": {"results": {"0": {"snippet": "dict-key-zero"}}}}
    assert _resolve_attr_ref({"var": "m", "path": ["results", "0", "snippet"]}, variables) == "dict-key-zero"


def test_attr_path_list_rejects_string_index() -> None:
    variables = {"xs": [{"a": 1}]}
    with pytest.raises(DSLExecutionError, match="JSON integer"):
        _resolve_attr_ref({"var": "xs", "path": ["foo"]}, variables)


def test_attr_path_list_index_out_of_range() -> None:
    variables = {"xs": [1]}
    with pytest.raises(DSLExecutionError, match="out of range"):
        _resolve_attr_ref({"var": "xs", "path": [9]}, variables)


def test_attr_path_unknown_variable() -> None:
    with pytest.raises(DSLExecutionError, match="unknown variable"):
        _resolve_attr_ref({"var": "missing", "path": ["a"]}, {})


def test_attr_path_rejects_string_where_list_index_expected() -> None:
    variables = {"hits": {"results": [{"snippet": "x"}]}}
    with pytest.raises(DSLExecutionError, match="JSON integer"):
        _resolve_attr_ref({"var": "hits", "path": ["results", "0", "snippet"]}, variables)


def test_attr_path_root_list() -> None:
    variables = {"xs": [{"k": 1}, {"k": 2}]}
    assert _resolve_attr_ref({"var": "xs", "path": [0, "k"]}, variables) == 1


def test_attr_path_invalid_path_type() -> None:
    with pytest.raises(DSLExecutionError, match="attr.path must"):
        _resolve_attr_ref({"var": "x", "path": None}, {"x": 1})  # type: ignore[dict-item]
