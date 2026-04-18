from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSchema, ToolSet

@dataclass(frozen=True)
class ToolMappingCandidate:
    """Pairwise mapping evaluation result for an abstract/concrete tool pair."""

    abstract_tool: str
    concrete_tool: str
    similarity: float
    status: str
    input_mapping_code: str
    output_mapping_code: str
    rationale: str
    error: str

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, similarity: float | None = None) -> "ToolMappingCandidate":
        abstract_tool = str(data.get("abstract_tool", "")).strip()
        concrete_tool = str(data.get("concrete_tool", "")).strip()
        status = str(data.get("status", "")).strip().lower()
        input_mapping_code = str(data.get("input_mapping", "")).strip()
        output_mapping_code = str(data.get("output_mapping", "")).strip()
        rationale = str(data.get("rationale", "")).strip()
        error = str(data.get("error", "")).strip()

        if not abstract_tool:
            raise ValueError("mapping.abstract_tool must not be empty")
        if not concrete_tool:
            raise ValueError("mapping.concrete_tool must not be empty")
        if status not in {"success", "failure"}:
            raise ValueError(f"mapping.status must be 'success' or 'failure' for '{abstract_tool}'")
        if status == "success":
            if not input_mapping_code:
                raise ValueError(f"input_mapping must not be empty for successful mapping '{abstract_tool}'")
            if not output_mapping_code:
                raise ValueError(f"output_mapping must not be empty for successful mapping '{abstract_tool}'")
        if status == "failure" and not error:
            raise ValueError(f"error must not be empty for failed mapping '{abstract_tool}'")

        resolved_similarity = float(similarity) if similarity is not None else float(data.get("similarity", 0.0))

        return cls(
            abstract_tool=abstract_tool,
            concrete_tool=concrete_tool,
            similarity=resolved_similarity,
            status=status,
            input_mapping_code=input_mapping_code,
            output_mapping_code=output_mapping_code,
            rationale=rationale,
            error=error,
        )

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "abstract_tool": self.abstract_tool,
            "concrete_tool": self.concrete_tool,
            "similarity": self.similarity,
            "status": self.status,
            "rationale": self.rationale,
        }
        if self.status == "success":
            payload["input_mapping"] = self.input_mapping_code
            payload["output_mapping"] = self.output_mapping_code
        else:
            payload["error"] = self.error
        return payload

    @property
    def compatible(self) -> bool:
        return self.status == "success"


@dataclass(frozen=True)
class ToolMapping:
    """Selected mapping from one abstract tool to one concrete tool."""

    abstract_tool: str
    concrete_tool: str
    input_mapping_code: str
    output_mapping_code: str
    similarity: float
    rationale: str

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        similarity: float | None = None,
    ) -> "ToolMapping":
        abstract_tool = str(data.get("abstract_tool", "")).strip()
        concrete_tool = str(data.get("concrete_tool", "")).strip()
        input_mapping_code = str(data.get("input_mapping", "")).strip()
        output_mapping_code = str(data.get("output_mapping", "")).strip()
        rationale = str(data.get("rationale", "")).strip()

        if not abstract_tool:
            raise ValueError("mapping.abstract_tool must not be empty")
        if not concrete_tool:
            raise ValueError("mapping.concrete_tool must not be empty")
        if not input_mapping_code:
            raise ValueError(f"input_mapping must not be empty for '{abstract_tool}'")
        if not output_mapping_code:
            raise ValueError(f"output_mapping must not be empty for '{abstract_tool}'")
        if not rationale:
            raise ValueError(f"mapping rationale must not be empty for '{abstract_tool}'")

        resolved_similarity = float(similarity) if similarity is not None else float(data.get("similarity", 0.0))

        return cls(
            abstract_tool=abstract_tool,
            concrete_tool=concrete_tool,
            input_mapping_code=input_mapping_code,
            output_mapping_code=output_mapping_code,
            similarity=resolved_similarity,
            rationale=rationale,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "abstract_tool": self.abstract_tool,
            "concrete_tool": self.concrete_tool,
            "input_mapping": self.input_mapping_code,
            "output_mapping": self.output_mapping_code,
            "similarity": self.similarity,
            "rationale": self.rationale,
        }


@dataclass(frozen=True)
class ToolMappingSet:
    """Result bundle for abstract-to-concrete mapping."""

    mappings: list[ToolMapping]
    candidates: list[ToolMappingCandidate]

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        expected_abstract_tools: ToolSet | None = None,
    ) -> "ToolMappingSet":
        raw_mappings = data.get("mappings", [])
        raw_candidates = data.get("candidates", data.get("pairwise", []))
        if not isinstance(raw_mappings, list):
            raise ValueError("mappings must be a list")
        if not isinstance(raw_candidates, list):
            raise ValueError("candidates must be a list")

        mappings = [ToolMapping.from_dict(item) for item in raw_mappings]
        candidates = [ToolMappingCandidate.from_dict(item) for item in raw_candidates]

        if expected_abstract_tools is not None:
            tool_schemas = {tool.name: tool for tool in expected_abstract_tools.tools}
            expected_names = set(tool_schemas)
            mapped_names = {mapping.abstract_tool for mapping in mappings}
            missing = expected_names - mapped_names
            if missing:
                missing_str = ", ".join(sorted(missing))
                raise ValueError(f"missing mappings for abstract tools: {missing_str}")
            unexpected = mapped_names - expected_names
            if unexpected:
                unexpected_str = ", ".join(sorted(unexpected))
                raise ValueError(f"unexpected mappings for unknown abstract tools: {unexpected_str}")
            for mapping in mappings:
                if mapping.abstract_tool not in tool_schemas:
                    raise ValueError(f"mapping for unknown abstract tool '{mapping.abstract_tool}'")

        return cls(mappings=mappings, candidates=candidates)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mappings": [mapping.to_dict() for mapping in self.mappings],
            "candidates": [row.to_dict() for row in self.candidates],
        }

    def as_runtime_registry(self) -> dict[str, dict[str, Any]]:
        registry: dict[str, dict[str, Any]] = {}
        for mapping in self.mappings:
            registry[mapping.abstract_tool] = {
                "concrete_tool": mapping.concrete_tool,
                "input_mapping": mapping.input_mapping_code,
                "output_mapping": mapping.output_mapping_code,
                "rationale": mapping.rationale,
                "similarity": mapping.similarity,
            }
        return registry
