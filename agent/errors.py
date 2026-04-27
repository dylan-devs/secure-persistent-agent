from __future__ import annotations

from typing import Any


class AgentError(Exception):
    """Base class for recoverable agent-level failures outside DSL execution."""

    def to_dict(self) -> dict[str, Any]:
        return {}


class InvalidModelResponseError(AgentError):
    """Raised when an LLM returns output that cannot be parsed or validated for a pipeline stage."""

    def __init__(self, message: str, *, stage: str) -> None:
        super().__init__(message)
        self.stage = stage

    def to_dict(self) -> dict[str, Any]:
        return {"stage": self.stage}


class AgentToolMappingError(AgentError):
    """Raised when abstract-to-concrete tool mapping cannot produce a usable mapping."""

    def __init__(
        self,
        message: str,
        *,
        abstract_tool_name: str,
        candidate_count: int,
        candidate_errors: list[str] | None = None,
        candidates: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.abstract_tool_name = abstract_tool_name
        self.candidate_count = candidate_count
        self.candidate_errors = list(candidate_errors or [])
        self.candidates = [dict(candidate) for candidate in candidates or []]

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "abstract_tool_name": self.abstract_tool_name,
            "candidate_count": self.candidate_count,
        }
        if self.candidate_errors:
            payload["candidate_errors"] = list(self.candidate_errors)
        if self.candidates:
            payload["candidates"] = [dict(candidate) for candidate in self.candidates]
        return payload


class NoMappingCandidatesError(AgentToolMappingError):
    """Raised when the embedding prefilter finds no concrete candidates."""

    def __init__(
        self,
        *,
        abstract_tool_name: str,
        similarity_threshold: float,
        concrete_tool_count: int,
    ) -> None:
        super().__init__(
            (
                f"unable to map abstract tool '{abstract_tool_name}': no concrete candidates "
                f"passed similarity threshold {similarity_threshold}"
            ),
            abstract_tool_name=abstract_tool_name,
            candidate_count=0,
        )
        self.similarity_threshold = similarity_threshold
        self.concrete_tool_count = concrete_tool_count

    def to_dict(self) -> dict[str, Any]:
        payload = super().to_dict()
        payload["similarity_threshold"] = self.similarity_threshold
        payload["concrete_tool_count"] = self.concrete_tool_count
        return payload


class NoSuccessfulToolMappingError(AgentToolMappingError):
    """Raised when candidates exist but all pairwise mapping checks fail."""

