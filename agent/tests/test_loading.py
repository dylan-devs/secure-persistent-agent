from __future__ import annotations

from pathlib import Path

from agent.abstract_tools import ToolSet
from agent.loading import (
    FILE_TOOL_IMPL_MODULE,
    build_tool_import_registry,
    load_tool_implementations,
    load_tool_module,
)


def test_load_tool_implementations_returns_import_registry_for_module() -> None:
    tools = ToolSet.from_dict(
        {
            "tools": [
                {
                    "name": "concat_text",
                    "description": "concat",
                    "input_schema": {"type": "object"},
                    "output_schema": {"type": "object"},
                }
            ]
        }
    )
    implementations, import_registry = load_tool_implementations(
        concrete_tools=tools,
        module_name="dsl.tests.tool_impls",
        module_file=None,
    )
    assert "concat_text" in implementations
    assert import_registry == {"concat_text": "dsl.tests.tool_impls:concat_text"}


def test_load_tool_implementations_file_based_uses_stable_module_name(
    tmp_path: Path,
) -> None:
    impl_file = tmp_path / "custom_tools.py"
    impl_file.write_text(
        "def web_search(*, query: str, max_results: int = 3):\n"
        "    return {'query_normalized': query, 'results': []}\n",
        encoding="utf-8",
    )
    tools = ToolSet.from_dict(
        {
            "tools": [
                {
                    "name": "web_search",
                    "description": "search",
                    "input_schema": {"type": "object"},
                    "output_schema": {"type": "object"},
                }
            ]
        }
    )
    implementations, import_registry = load_tool_implementations(
        concrete_tools=tools,
        module_name="ignored.module",
        module_file=str(impl_file),
    )
    assert callable(implementations["web_search"])
    assert import_registry == {"web_search": f"{FILE_TOOL_IMPL_MODULE}:web_search"}
    module = load_tool_module(module_name="ignored", module_file=str(impl_file))
    assert module.__name__ == FILE_TOOL_IMPL_MODULE
    assert Path(module.__file__).resolve() == impl_file.resolve()


def test_build_tool_import_registry_module_vs_file() -> None:
    assert build_tool_import_registry(
        tool_names=["a"],
        module_name="cli.config.tool_impls",
        module_file=None,
    ) == {"a": "cli.config.tool_impls:a"}
    assert build_tool_import_registry(
        tool_names=["a"],
        module_name="cli.config.tool_impls",
        module_file="/tmp/x.py",
    ) == {"a": f"{FILE_TOOL_IMPL_MODULE}:a"}
