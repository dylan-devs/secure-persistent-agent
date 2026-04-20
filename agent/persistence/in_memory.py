from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from dsl.types import SecurityLabel

from .models import PersistedArtifact


@dataclass
class InMemoryPersistence:
    """Simple persistence backend for cross-query artifact reuse."""

    _artifacts: dict[str, PersistedArtifact] = field(default_factory=dict)

    def put(
        self,
        artifact_id: str,
        value: Any,
        *,
        label: SecurityLabel | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PersistedArtifact:
        normalized = artifact_id.strip()
        if not normalized:
            raise ValueError("artifact_id must not be empty")
        normalized_label = label or SecurityLabel(confidentiality="public", integrity="trusted")
        artifact = PersistedArtifact(
            artifact_id=normalized,
            value=value,
            label=normalized_label,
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
                "label": {
                    "confidentiality": artifact.label.confidentiality,
                    "integrity": artifact.label.integrity,
                },
                "abstract_metadata": artifact.metadata,
            }
        return payload

    def artifacts_for_planner(self) -> list[dict[str, Any]]:
        """Stable-order summaries for planner prompts (metadata only, no values)."""
        rows: list[dict[str, Any]] = []
        for artifact_id, artifact in sorted(self._artifacts.items()):
            meta = artifact.metadata
            schema = meta.get("schema", {})
            if not isinstance(schema, dict):
                schema = {}
            rows.append(
                {
                    "reference": str(meta.get("reference", artifact_id)),
                    "intent": str(meta.get("intent", "")),
                    "output_semantics": str(meta.get("output_semantics", "")),
                    "schema": schema,
                }
            )
        return rows

