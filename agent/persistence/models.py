from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PersistedArtifact:
    artifact_id: str
    value: Any
    metadata: dict[str, Any] = field(default_factory=dict)

