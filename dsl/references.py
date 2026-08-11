from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import DSLConfigError
from .types import ReferenceArtifact, SecurityLabel


@dataclass
class ReferenceStore:
    """In-memory artifact store for MVP runtime."""

    artifacts: dict[str, ReferenceArtifact]

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "ReferenceStore":
        parsed: dict[str, ReferenceArtifact] = {}
        for artifact_id, raw in data.items():
            if not isinstance(raw, dict):
                raise DSLConfigError(f"reference '{artifact_id}' must be an object")
            label_cfg = raw.get("label")
            if not isinstance(label_cfg, dict):
                raise DSLConfigError(f"reference '{artifact_id}' missing label object")
            conf = str(label_cfg.get("confidentiality", "")).strip()
            integ = str(label_cfg.get("integrity", "")).strip()
            if not conf or not integ:
                raise DSLConfigError(f"reference '{artifact_id}' has invalid label")
            metadata = raw.get("abstract_metadata", {})
            if not isinstance(metadata, dict):
                raise DSLConfigError(f"reference '{artifact_id}' abstract_metadata must be an object")
            parsed[artifact_id] = ReferenceArtifact(
                artifact_id=artifact_id,
                value=raw.get("value"),
                label=SecurityLabel(confidentiality=conf, integrity=integ),
                abstract_metadata=metadata,
            )
        return cls(artifacts=parsed)

    def get_value(self, artifact_id: str) -> Any:
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            raise KeyError(f"unknown artifact_id: {artifact_id}")
        return artifact.value

    def get_label(self, artifact_id: str) -> SecurityLabel:
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            raise KeyError(f"unknown artifact_id: {artifact_id}")
        return artifact.label

    def get_metadata(self, artifact_id: str) -> dict[str, Any]:
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            raise KeyError(f"unknown artifact_id: {artifact_id}")
        return dict(artifact.abstract_metadata)
