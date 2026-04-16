from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PersistedArtifact:
    artifact_id: str
    value: Any
    label: dict[str, str] = field(
        default_factory=lambda: {"confidentiality": "public", "integrity": "trusted"}
    )
    metadata: dict[str, Any] = field(default_factory=dict)

