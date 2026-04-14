from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import AbstractToolSet, JsonSchemaObject


@dataclass(frozen=True)
class ConcreteToolSchema:
    """Concrete executable tool schema available at runtime."""

    name: str
    description: str
    input_schema: JsonSchemaObject
    output_schema: JsonSchemaObject

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConcreteToolSchema":
        name = str(data.get("name", "")).strip()
        description = str(data.get("description", "")).strip()
        if not name:
            raise ValueError("concrete tool name must not be empty")
        if not description:
            raise ValueError(f"concrete tool description must not be empty for '{name}'")

        return cls(
            name=name,
            description=description,
            input_schema=JsonSchemaObject.from_dict(
                data.get("input_schema", {}),
                field_name=f"concrete input_schema for '{name}'",
            ),
            output_schema=JsonSchemaObject.from_dict(
                data.get("output_schema", {}),
                field_name=f"concrete output_schema for '{name}'",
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
class ConcreteToolSet:
    """Container for available concrete tool schemas."""

    tools: list[ConcreteToolSchema]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConcreteToolSet":
        raw_tools = data.get("tools", [])
        if not isinstance(raw_tools, list):
            raise ValueError("concrete tools must be a list")
        if not raw_tools:
            raise ValueError("concrete tools must contain at least one tool schema")

        tools = [ConcreteToolSchema.from_dict(item) for item in raw_tools]
        return cls(tools=tools)

    def to_dict(self) -> dict[str, Any]:
        return {"tools": [tool.to_dict() for tool in self.tools]}


@dataclass(frozen=True)
class ToolMapping:
    """Mapping from one abstract tool to a concrete tool."""

    abstract_tool: str
    concrete_tool: str
    compatible: bool
    input_mapping: dict[str, str]
    output_mapping: dict[str, str]
    gaps: list[str]
    rationale: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolMapping":
        abstract_tool = str(data.get("abstract_tool", "")).strip()
        concrete_tool = str(data.get("concrete_tool", "")).strip()
        rationale = str(data.get("rationale", "")).strip()
        compatible = bool(data.get("compatible", False))
        input_mapping = data.get("input_mapping", {})
        output_mapping = data.get("output_mapping", {})
        gaps = data.get("gaps", [])

        if not abstract_tool:
            raise ValueError("mapping.abstract_tool must not be empty")
        if not concrete_tool:
            raise ValueError("mapping.concrete_tool must not be empty")
        if not isinstance(input_mapping, dict):
            raise ValueError(f"input_mapping must be an object for '{abstract_tool}'")
        if not isinstance(output_mapping, dict):
            raise ValueError(f"output_mapping must be an object for '{abstract_tool}'")
        if not isinstance(gaps, list) or not all(isinstance(item, str) for item in gaps):
            raise ValueError(f"gaps must be a list of strings for '{abstract_tool}'")
        if compatible and (not input_mapping or not output_mapping):
            raise ValueError(
                f"compatible mapping for '{abstract_tool}' must include input and output mappings"
            )
        if not rationale:
            raise ValueError(f"mapping rationale must not be empty for '{abstract_tool}'")

        return cls(
            abstract_tool=abstract_tool,
            concrete_tool=concrete_tool,
            compatible=compatible,
            input_mapping=input_mapping,
            output_mapping=output_mapping,
            gaps=gaps,
            rationale=rationale,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "abstract_tool": self.abstract_tool,
            "concrete_tool": self.concrete_tool,
            "compatible": self.compatible,
            "input_mapping": self.input_mapping,
            "output_mapping": self.output_mapping,
            "gaps": self.gaps,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class ToolMappingSet:
    """Result bundle for abstract-to-concrete mapping."""

    mappings: list[ToolMapping]

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        expected_abstract_tools: AbstractToolSet | None = None,
    ) -> "ToolMappingSet":
        raw_mappings = data.get("mappings", [])
        if not isinstance(raw_mappings, list):
            raise ValueError("mappings must be a list")
        if not raw_mappings:
            raise ValueError("mappings must contain at least one item")

        mappings = [ToolMapping.from_dict(item) for item in raw_mappings]

        if expected_abstract_tools is not None:
            expected_names = {tool.name for tool in expected_abstract_tools.tools}
            mapped_names = {mapping.abstract_tool for mapping in mappings}
            missing = expected_names - mapped_names
            if missing:
                missing_str = ", ".join(sorted(missing))
                raise ValueError(f"missing mappings for abstract tools: {missing_str}")

        return cls(mappings=mappings)

    def to_dict(self) -> dict[str, Any]:
        return {"mappings": [mapping.to_dict() for mapping in self.mappings]}
