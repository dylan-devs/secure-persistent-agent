from __future__ import annotations

from typing import Any, Protocol

from .models import PersistedArtifact


class SupportsPersistence(Protocol):
    def put(
        self,
        artifact_id: str,
        value: Any,
        *,
        label: dict[str, str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PersistedArtifact: ...

    def get(self, artifact_id: str) -> PersistedArtifact: ...

    def has(self, artifact_id: str) -> bool: ...

    def to_reference_payload(self) -> dict[str, dict[str, Any]]: ...

    def artifacts_for_planner(self) -> list[dict[str, Any]]: ...

