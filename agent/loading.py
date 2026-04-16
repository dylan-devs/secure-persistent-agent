from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any

from agent.abstract_concrete_mapping import ConcreteToolSet


def load_json_object(path: str) -> dict[str, Any]:
    """Load a JSON file whose root value is an object."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"file not found: {file_path}")
    raw = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"expected a top-level JSON object in: {file_path}")
    return raw


def load_concrete_tool_set(path: str) -> ConcreteToolSet:
    """Load concrete tool schemas from a JSON file."""
    return ConcreteToolSet.from_dict(load_json_object(path))


def load_tool_module(*, module_name: str, module_file: str | None) -> Any:
    """Load a Python module by dotted name or from an explicit file path."""
    if module_file:
        file_path = Path(module_file)
        if not file_path.exists():
            raise FileNotFoundError(f"tool implementation file not found: {file_path}")
        spec = importlib.util.spec_from_file_location("agent_tool_impls", file_path)
        if spec is None or spec.loader is None:
            raise ValueError(f"unable to load module from path: {file_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return importlib.import_module(module_name)


def load_tool_implementations(
    *,
    concrete_tools: ConcreteToolSet,
    module_name: str,
    module_file: str | None,
) -> dict[str, Any]:
    """Resolve callables named after each concrete tool in the loaded module."""
    module = load_tool_module(module_name=module_name, module_file=module_file)
    implementations: dict[str, Any] = {}
    missing: list[str] = []
    for tool in concrete_tools.tools:
        candidate = getattr(module, tool.name, None)
        if callable(candidate):
            implementations[tool.name] = candidate
        else:
            missing.append(tool.name)
    if missing:
        missing_text = ", ".join(sorted(missing))
        raise ValueError(
            f"missing callable tool implementations for: {missing_text}. "
            f"Add them in module '{module.__name__}'."
        )
    return implementations


__all__ = [
    "load_json_object",
    "load_concrete_tool_set",
    "load_tool_module",
    "load_tool_implementations",
]
