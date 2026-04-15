from __future__ import annotations

import pytest

from agent.persistence import InMemoryPersistence


def test_persistence_put_and_get_roundtrip() -> None:
    store = InMemoryPersistence()
    stored = store.put("artifact_a", {"text": "hello"}, metadata={"intent": "seed"})

    assert stored.artifact_id == "artifact_a"
    assert stored.value == {"text": "hello"}
    assert stored.metadata == {"intent": "seed"}
    assert store.has("artifact_a") is True

    loaded = store.get("artifact_a")
    assert loaded.value == {"text": "hello"}
    assert loaded.metadata == {"intent": "seed"}


def test_persistence_get_missing_raises_key_error() -> None:
    store = InMemoryPersistence()
    with pytest.raises(KeyError):
        store.get("missing")


def test_persistence_to_reference_payload_uses_runtime_shape() -> None:
    store = InMemoryPersistence()
    store.put("artifact_a", "value-a", metadata={"source": "test"})

    payload = store.to_reference_payload()
    assert payload["artifact_a"]["value"] == "value-a"
    assert payload["artifact_a"]["label"] == {"confidentiality": "public", "integrity": "trusted"}
    assert payload["artifact_a"]["abstract_metadata"] == {"source": "test"}
