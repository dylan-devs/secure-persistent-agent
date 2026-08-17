from __future__ import annotations

import json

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


def test_persistence_query_history_lifecycle() -> None:
    store = InMemoryPersistence()

    q1 = store.begin_query("first question")
    assert q1 == "q1"
    assert store.current_query_id() == "q1"
    assert store.queries_for_planner() == []

    store.finish_query(q1, ["joined:step1"])
    assert store.current_query_id() is None
    assert store.queries_for_planner() == [
        {
            "query_id": "q1",
            "query": "first question",
            "produced_artifacts": ["joined:step1"],
        }
    ]

    q2 = store.begin_query("second question")
    assert q2 == "q2"
    assert store.queries_for_planner() == [
        {
            "query_id": "q1",
            "query": "first question",
            "produced_artifacts": ["joined:step1"],
        }
    ]
    store.finish_query(q2, [])
    assert len(store.queries_for_planner()) == 2


def test_persistence_artifacts_for_planner_includes_source_query_id() -> None:
    store = InMemoryPersistence()
    store.put(
        "joined:step1",
        {"text": "hello"},
        metadata={
            "reference": "joined:step1",
            "intent": "join",
            "output_semantics": "joined text",
            "schema": {"type": "object"},
            "source_query_id": "q1",
        },
    )

    assert store.artifacts_for_planner() == [
        {
            "reference": "joined:step1",
            "intent": "join",
            "output_semantics": "joined text",
            "schema": {"type": "object"},
            "source_query_id": "q1",
        }
    ]


def test_persistence_artifacts_for_planner_includes_values_when_requested() -> None:
    store = InMemoryPersistence()
    store.put(
        "joined:step1",
        {"text": "hello world"},
        metadata={
            "reference": "joined:step1",
            "intent": "join",
            "output_semantics": "joined text",
            "schema": {"type": "object"},
            "source_query_id": "q1",
        },
    )

    metadata_only = store.artifacts_for_planner()
    assert "value" not in metadata_only[0]

    with_values = store.artifacts_for_planner(include_values=True)
    assert with_values[0]["value"] == {"text": "hello world"}
    assert with_values[0]["reference"] == "joined:step1"


def test_persistence_artifacts_for_planner_jsonifies_non_serializable_values() -> None:
    from datetime import datetime

    store = InMemoryPersistence()
    store.put(
        "stamp:1",
        datetime(2026, 1, 1, 12, 0, 0),
        metadata={
            "reference": "stamp:1",
            "intent": "timestamp",
            "output_semantics": "a datetime",
            "schema": {},
        },
    )

    row = store.artifacts_for_planner(include_values=True)[0]
    json.dumps(row)
