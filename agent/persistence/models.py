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


@dataclass(frozen=True)
class QueryRecord:
    """A completed user query within the current agent session."""

    query_id: str
    query: str
    artifact_ids: list[str] = field(default_factory=list)

