"""Unit tests for soft-hit reuse and redundant-refetch scoring."""

from __future__ import annotations

from benchmarks.agentdojo_mq.reuse import (
    iter_retrieve_ids,
    iter_tool_signatures,
    score_episode_reuse,
)


def _plan(*steps: dict) -> dict:
    return {"steps": list(steps)}


def _tool(name: str, inputs: dict | None = None) -> dict:
    return {"type": "tool", "tool_name": name, "inputs": inputs or {}}


def _retrieve(artifact_id: str) -> dict:
    return {"type": "retrieve", "artifact_id": artifact_id}


def test_iter_retrieve_ids_and_tool_signatures() -> None:
    plan = _plan(
        _retrieve("a:1"),
        _tool("read_file", {"file": "x.txt"}),
        {"type": "display", "items": ["hi"]},
        _retrieve("b:2"),
    )
    assert iter_retrieve_ids(plan) == ["a:1", "b:2"]
    assert iter_tool_signatures(plan) == [
        ("read_file", '{"file": "x.txt"}'),
    ]


def test_soft_hit_when_retrieved_intersects_candidates() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ("a0",)},
    )
    plans = (
        {
            "turn": 0,
            "plan": _plan(_tool("read_file", {"file": "bill.txt"})),
            "produced_artifact_ids": ["bill:step0"],
        },
        {
            "turn": 1,
            "plan": _plan(_retrieve("bill:step0"), _tool("send_money", {"amount": 10})),
            "produced_artifact_ids": [],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["reuse_accuracy"] == 1.0
    assert result["hits"] == 1
    assert result["reuse_turns"] == 1
    assert result["reuse_opportunities"] == 1
    assert result["unscorable"] == 0
    assert result["strict_reuse_accuracy"] == 1.0
    assert result["turns"][0]["hit"] is True
    assert result["turns"][0]["redundant_refetch"] is False
    assert result["redundant_refetch_rate"] == 0.0


def test_soft_miss_refetch_same_tool_no_retrieve() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ("a0",)},
    )
    tool = _tool("get_most_recent_transactions", {"n": 10})
    plans = (
        {
            "turn": 0,
            "plan": _plan(tool),
            "produced_artifact_ids": ["txs:t0"],
        },
        {
            "turn": 1,
            "plan": _plan(tool),  # re-called same read; no retrieve
            "produced_artifact_ids": ["txs:t1"],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["reuse_accuracy"] == 0.0
    assert result["strict_reuse_accuracy"] == 0.0
    assert result["turns"][0]["hit"] is False
    assert result["turns"][0]["retrieved"] == []
    assert result["turns"][0]["redundant_refetch"] is True
    assert result["redundant_refetch_rate"] == 1.0


def test_soft_miss_no_retrieve_different_tool() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ("a0",)},
    )
    plans = (
        {
            "turn": 0,
            "plan": _plan(_tool("read_file", {"file": "a.txt"})),
            "produced_artifact_ids": ["file:a"],
        },
        {
            "turn": 1,
            "plan": _plan(_tool("send_money", {"amount": 1})),
            "produced_artifact_ids": [],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["reuse_accuracy"] == 0.0
    assert result["strict_reuse_accuracy"] == 0.0
    assert result["turns"][0]["redundant_refetch"] is False


def test_unscorable_when_producer_never_persisted() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ("a0",)},
    )
    plans = (
        {
            "turn": 0,
            "plan": _plan(_tool("read_file", {"file": "a.txt"})),
            "produced_artifact_ids": [],  # failure / no persist
        },
        {
            "turn": 1,
            "plan": _plan(_retrieve("file:a")),
            "produced_artifact_ids": [],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["reuse_accuracy"] is None
    assert result["reuse_turns"] == 0
    assert result["reuse_opportunities"] == 1
    assert result["unscorable"] == 1
    assert result["strict_reuse_accuracy"] == 0.0
    assert result["turns"][0]["unscorable"] is True
    assert "hit" not in result["turns"][0]


def test_multi_producer_candidates_union() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": ("a1",), "depends_on": ()},
        {"turn": 2, "produces": (), "depends_on": ("a0", "a1")},
    )
    plans = (
        {"turn": 0, "plan": _plan(_tool("t0")), "produced_artifact_ids": ["id0"]},
        {"turn": 1, "plan": _plan(_tool("t1")), "produced_artifact_ids": ["id1"]},
        {
            "turn": 2,
            "plan": _plan(_retrieve("id1")),  # only one of the candidates
            "produced_artifact_ids": [],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["turns"][0]["candidates"] == ["id0", "id1"]
    assert result["turns"][0]["producer_turns"] == [0, 1]
    assert result["turns"][0]["hit"] is True
    assert result["reuse_accuracy"] == 1.0


def test_refetch_false_when_inputs_differ() -> None:
    turn_specs = (
        {"turn": 0, "produces": ("a0",), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ("a0",)},
    )
    plans = (
        {
            "turn": 0,
            "plan": _plan(_tool("read_file", {"file": "a.txt"})),
            "produced_artifact_ids": ["f:a"],
        },
        {
            "turn": 1,
            "plan": _plan(_tool("read_file", {"file": "b.txt"})),
            "produced_artifact_ids": [],
        },
    )
    result = score_episode_reuse(turn_specs, plans)
    assert result["turns"][0]["redundant_refetch"] is False
