from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from dsl.types import SecurityLabel


@dataclass(frozen=True)
class PersistedArtifact:
    artifact_id: str
    value: Any
    label: SecurityLabel = field(
        default_factory=lambda: SecurityLabel(confidentiality="public", integrity="trusted")
    )
    metadata: dict[str, Any] = field(default_factory=dict)

