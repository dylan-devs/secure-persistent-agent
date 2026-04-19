from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class JsonSchemaObject:
    """Minimal JSON Schema object wrapper."""

    schema: dict[str, Any]

    @classmethod
    def from_dict(cls, data: Any, *, field_name: str) -> "JsonSchemaObject":
        if not isinstance(data, dict):
            raise ValueError(f"{field_name} must be an object")
        if str(data.get("type", "")).strip() != "object":
            raise ValueError(f"{field_name}.type must be 'object'")
        properties = data.get("properties", {})
        if not isinstance(properties, dict):
            raise ValueError(f"{field_name}.properties must be an object")
        required = data.get("required", [])
        if not isinstance(required, list):
            raise ValueError(f"{field_name}.required must be a list if provided")
        return cls(schema=data)

    def to_dict(self) -> dict[str, Any]:
        return self.schema


@dataclass(frozen=True)
class ToolSchema:
    """Tool schema with normalized fields for planning and execution."""

    name: str
    description: str
    input_schema: JsonSchemaObject
    output_schema: JsonSchemaObject

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolSchema":
        name = str(data.get("name", "")).strip()
        description = str(data.get("description", "")).strip()
        if not name:
            raise ValueError("name must not be empty")
        if not description:
            raise ValueError(f"description must not be empty for '{name}'")

        return cls(
            name=name,
            description=description,
            input_schema=JsonSchemaObject.from_dict(
                data.get("input_schema", {}),
                field_name=f"input_schema for '{name}'",
            ),
            output_schema=JsonSchemaObject.from_dict(
                data.get("output_schema", {}),
                field_name=f"output_schema for '{name}'",
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema.to_dict(),
            "output_schema": self.output_schema.to_dict(),
        }


@dataclass(frozen=True)
class ToolSet:
    """Container for tool schemas."""

    tools: list[ToolSchema]

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        require_at_least_one_tool: bool = False,
    ) -> "ToolSet":
        raw_tools = data.get("tools", [])

        if not isinstance(raw_tools, list):
            raise ValueError("tools must be a list")
        if require_at_least_one_tool and not raw_tools:
            raise ValueError("tools must contain at least one tool schema")

        tools = [ToolSchema.from_dict(item) for item in raw_tools]
        return cls(tools=tools)

    def to_dict(self) -> dict[str, Any]:
        return {"tools": [tool.to_dict() for tool in self.tools]}

    def to_input_schemas(self) -> dict[str, dict[str, Any]]:
        return {tool.name: tool.input_schema.to_dict() for tool in self.tools}

    def to_output_schemas(self) -> dict[str, dict[str, Any]]:
        return {tool.name: tool.output_schema.to_dict() for tool in self.tools}

