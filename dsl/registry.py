from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any, Callable

from .errors import DSLConfigError

ToolCallable = Callable[[dict[str, Any]], Any]


@dataclass
class ToolRegistry:
    """Tool name to callable registry."""

    tools: dict[str, ToolCallable]

    @classmethod
    def from_import_paths(cls, mapping: dict[str, str]) -> "ToolRegistry":
        if not mapping:
            raise DSLConfigError("tool_registry cannot be empty")
        tools: dict[str, ToolCallable] = {}
        for tool_name, import_path in mapping.items():
            module_name, separator, func_name = import_path.partition(":")
            if not separator:
                raise DSLConfigError(
                    f"tool_registry entry for '{tool_name}' must use module:function format"
                )
            module = import_module(module_name)
            candidate = getattr(module, func_name, None)
            if candidate is None or not callable(candidate):
                raise DSLConfigError(f"tool callable not found: {import_path}")
            tools[tool_name] = candidate
        return cls(tools=tools)

    def call(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        tool = self.tools.get(tool_name)
        if tool is None:
            raise DSLConfigError(f"tool implementation not registered: {tool_name}")
        return tool(inputs)
