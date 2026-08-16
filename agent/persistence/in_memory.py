from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from dsl.types import SecurityLabel

from .models import PersistedArtifact, QueryRecord


def _json_ready_value(value: Any) -> Any:
    """Return ``value`` if JSON-serializable, otherwise a ``default=str`` round-trip."""
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return json.loads(json.dumps(value, default=str))


@dataclass
class InMemoryPersistence:
    """Simple persistence backend for cross-query artifact reuse."""

    _artifacts: dict[str, PersistedArtifact] = field(default_factory=dict)
    _queries: list[QueryRecord] = field(default_factory=list)
    _pending_query: tuple[str, str] | None = field(default=None, repr=False)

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

    def begin_query(self, query: str) -> str:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("query must not be empty")
        if self._pending_query is not None:
            raise RuntimeError("query already in progress")
        query_id = f"q{len(self._queries) + 1}"
        self._pending_query = (query_id, cleaned)
        return query_id

    def finish_query(self, query_id: str, artifact_ids: list[str]) -> None:
        if self._pending_query is None:
            return
        pending_id, text = self._pending_query
        if pending_id != query_id:
            raise ValueError(f"query_id mismatch: expected {pending_id!r}, got {query_id!r}")
        self._queries.append(
            QueryRecord(
                query_id=pending_id,
                query=text,
                artifact_ids=list(artifact_ids),
            )
        )
        self._pending_query = None

    def current_query_id(self) -> str | None:
        if self._pending_query is None:
            return None
        return self._pending_query[0]

    def queries_for_planner(self) -> list[dict[str, Any]]:
        """Completed prior queries in session order (excludes the in-flight query)."""
        return [
            {
                "query_id": record.query_id,
                "query": record.query,
                "produced_artifacts": list(record.artifact_ids),
            }
            for record in self._queries
        ]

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

    def artifacts_for_planner(self, *, include_values: bool = False) -> list[dict[str, Any]]:
        """Stable-order summaries for planner prompts.

        Default is metadata only (no values). When ``include_values`` is true, each
        row also includes a JSON-safe ``value`` from the stored artifact.
        """
        rows: list[dict[str, Any]] = []
        for artifact_id, artifact in sorted(self._artifacts.items()):
            meta = artifact.metadata
            schema = meta.get("schema", {})
            if not isinstance(schema, dict):
                schema = {}
            row: dict[str, Any] = {
                "reference": str(meta.get("reference", artifact_id)),
                "intent": str(meta.get("intent", "")),
                "output_semantics": str(meta.get("output_semantics", "")),
                "schema": schema,
            }
            source_query_id = str(meta.get("source_query_id", "")).strip()
            if source_query_id:
                row["source_query_id"] = source_query_id
            if include_values:
                row["value"] = _json_ready_value(artifact.value)
            rows.append(row)
        return rows
