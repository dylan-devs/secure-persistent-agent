from __future__ import annotations

from agent import Agent

from .tool_loading import load_json_object


def seed_persistence(agent: Agent, seed_file: str | None) -> None:
    if not seed_file:
        return
    payload = load_json_object(seed_file)
    entries = payload.get("artifacts")
    if not isinstance(entries, list):
        raise ValueError("seed artifacts file must contain an 'artifacts' array")
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        artifact_id = str(entry.get("artifact_id", "")).strip()
        if not artifact_id:
            continue
        agent.persistence.put(
            artifact_id=artifact_id,
            value=entry.get("value"),
            label=entry.get("label") if isinstance(entry.get("label"), dict) else None,
            metadata=entry.get("metadata") if isinstance(entry.get("metadata"), dict) else None,
        )
