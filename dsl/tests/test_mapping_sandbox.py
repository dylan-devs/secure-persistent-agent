from __future__ import annotations

import pytest

from dsl.mapping_sandbox import format_mapping_sandbox_for_prompt, get_mapping_exec_globals


def test_get_mapping_exec_globals_allows_practical_helpers() -> None:
    g = {**get_mapping_exec_globals()}
    assert "re" in g and "json" in g and "math" in g
    blt = g.get("__builtins__")
    assert isinstance(blt, dict)
    for name in ("int", "len", "all", "ValueError", "TypeError", "min", "max", "round"):
        assert name in blt, name
    for name in (
        "dict",
        "list",
        "tuple",
        "set",
        "zip",
        "range",
        "sorted",
    ):
        assert name in g, name


def test_mapping_sandbox_rejects_getattr() -> None:
    code = "def f(x): return getattr(x, 'a')"
    namespace: dict = {}
    g = {**get_mapping_exec_globals()}
    exec(compile(code, "<mapping>", "exec"), g, namespace)  # noqa: S102
    f = namespace["f"]
    with pytest.raises(NameError, match="getattr"):
        f({})


def test_format_mapping_sandbox_list_modules_and_builtins() -> None:
    text = format_mapping_sandbox_for_prompt()
    assert "json" in text and "ValueError" in text and "Modules and helpers" in text


def test_output_mapping_uses_json_module() -> None:
    code = "def output_mapping(r):\n    return json.loads(json.dumps(r))"
    namespace: dict = {}
    g = {**get_mapping_exec_globals()}
    exec(compile(code, "<mapping>", "exec"), g, namespace)  # noqa: S102
    out = namespace["output_mapping"]({"a": 1})
    assert out == {"a": 1}
