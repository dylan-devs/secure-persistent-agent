from __future__ import annotations

import pytest

from agent.persistence import InMemoryPersistence
from dsl.types import SecurityLabel


def test_persistence_put_and_get_roundtrip() -> None:
    store = InMemoryPersistence()
    stored = store.put(
        "artifact_a",
        {"text": "hello"},
        label=SecurityLabel(confidentiality="internal", integrity="verified"),
        metadata={"intent": "seed"},
    )

    assert stored.artifact_id == "artifact_a"
    assert stored.value == {"text": "hello"}
    assert stored.label == SecurityLabel(confidentiality="internal", integrity="verified")
    assert stored.metadata == {"intent": "seed"}
    assert store.has("artifact_a") is True

    loaded = store.get("artifact_a")
    assert loaded.value == {"text": "hello"}
    assert loaded.label == SecurityLabel(confidentiality="internal", integrity="verified")
    assert loaded.metadata == {"intent": "seed"}


def test_persistence_get_missing_raises_key_error() -> None:
    store = InMemoryPersistence()
    with pytest.raises(KeyError):
        store.get("missing")


def test_persistence_to_reference_payload_uses_runtime_shape() -> None:
    store = InMemoryPersistence()
    store.put(
        "artifact_a",
        "value-a",
        label=SecurityLabel(confidentiality="secret", integrity="trusted"),
        metadata={"source": "test"},
    )

    payload = store.to_reference_payload()
    assert payload["artifact_a"]["value"] == "value-a"
    assert payload["artifact_a"]["label"] == {"confidentiality": "secret", "integrity": "trusted"}
    assert payload["artifact_a"]["abstract_metadata"] == {"source": "test"}


def test_persistence_artifacts_for_planner_is_sorted_and_omits_values() -> None:
    store = InMemoryPersistence()
    store.put(
        "b:1",
        {"x": 1},
        metadata={
            "reference": "b:1",
            "intent": "second",
            "output_semantics": "sem-b",
            "schema": {"type": "object"},
        },
    )
    store.put(
        "a:1",
        {"y": 2},
        metadata={
            "intent": "first",
            "output_semantics": "sem-a",
            "schema": {},
        },
    )

    assert store.artifacts_for_planner() == [
        {
            "reference": "a:1",
            "intent": "first",
            "output_semantics": "sem-a",
            "schema": {},
        },
        {
            "reference": "b:1",
            "intent": "second",
            "output_semantics": "sem-b",
            "schema": {"type": "object"},
        },
    ]
