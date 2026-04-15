from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PersistedArtifact:
    artifact_id: str
    value: Any
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class InMemoryPersistence:
    """Simple persistence backend for cross-query artifact reuse."""

    _artifacts: dict[str, PersistedArtifact] = field(default_factory=dict)

    def put(self, artifact_id: str, value: Any, *, metadata: dict[str, Any] | None = None) -> PersistedArtifact:
        normalized = artifact_id.strip()
        if not normalized:
            raise ValueError("artifact_id must not be empty")
        artifact = PersistedArtifact(
            artifact_id=normalized,
            value=value,
            metadata=dict(metadata or {}),
        )
        self._artifacts[normalized] = artifact
        return artifact

    def get(self, artifact_id: str) -> PersistedArtifact:
        normalized = artifact_id.strip()
        if not normalized:
            raise ValueError("artifact_id must not be empty")
        artifact = self._artifacts.get(normalized)
        if artifact is None:
            raise KeyError(f"unknown artifact_id: {normalized}")
        return artifact

    def has(self, artifact_id: str) -> bool:
        normalized = artifact_id.strip()
        if not normalized:
            return False
        return normalized in self._artifacts

    def to_reference_payload(self) -> dict[str, dict[str, Any]]:
        payload: dict[str, dict[str, Any]] = {}
        for artifact_id, artifact in self._artifacts.items():
            payload[artifact_id] = {
                "value": artifact.value,
                "label": {"confidentiality": "public", "integrity": "trusted"},
                "abstract_metadata": artifact.metadata,
            }
        return payload
