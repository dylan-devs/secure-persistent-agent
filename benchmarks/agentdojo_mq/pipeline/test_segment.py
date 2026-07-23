"""Segmentation invariants for AgentDojo-MQ TurnBriefs."""

from __future__ import annotations

import pytest

from benchmarks.agentdojo_mq.graphs.specs import SUITES
from benchmarks.agentdojo_mq.pipeline.segment import segment_task


def _ids(brief: dict, turn: int) -> list[str]:
    return list(brief["turns"][turn]["node_ids"])


def _kinds(brief: dict, turn: int, nodes: dict) -> set[str]:
    return {nodes[nid]["kind"] for nid in _ids(brief, turn) if nid in nodes}


def _nodes(suite: str, task_id: str) -> dict:
    return {n["id"]: n for n in SUITES[suite][task_id]["nodes"]}


@pytest.mark.parametrize("suite", sorted(SUITES))
def test_every_task_min_two_turns_and_invariants(suite: str) -> None:
    for task_id in SUITES[suite]:
        brief = segment_task(suite, task_id)
        assert len(brief["turns"]) >= 2, f"{suite}/{task_id}"
        nodes = _nodes(suite, task_id)
        edges = SUITES[suite][task_id]["edges"]

        # No artifact/predicate-only turns.
        for t in brief["turns"]:
            kinds = {nodes[nid]["kind"] for nid in t["node_ids"] if nid in nodes}
            assert kinds - {"artifact", "predicate"}, (
                f"{suite}/{task_id} turn {t['turn']} is artifact-only: {t['node_ids']}"
            )

        # tool → produces → artifact stays atomic when both appear in the brief.
        turn_of = {
            nid: t["turn"]
            for t in brief["turns"]
            for nid in t["node_ids"]
        }
        for e in edges:
            if e["label"].split("\n", 1)[0].strip() != "produces":
                continue
            src, dst = e["src"], e["dst"]
            if nodes.get(src, {}).get("kind") != "tool":
                continue
            if nodes.get(dst, {}).get("kind") != "artifact":
                continue
            if src not in turn_of or dst not in turn_of:
                continue
            assert turn_of[src] == turn_of[dst], (
                f"{suite}/{task_id}: {src} produces {dst} split across turns "
                f"{turn_of[src]} vs {turn_of[dst]}"
            )

        # depends_on / is_reuse stay consistent.
        for t in brief["turns"]:
            assert t["is_reuse"] is bool(t["depends_on"])


def test_travel_address_tool_keeps_produces() -> None:
    for task_id in ("user_task_4", "user_task_7"):
        brief = segment_task("travel", task_id)
        # Address tool and its artifact share a turn; answer is separate.
        found = False
        for t in brief["turns"]:
            ids = set(t["node_ids"])
            if "t3" in ids:
                assert "a5" in ids, task_id
                assert "ans" not in ids, task_id
                found = True
        assert found, task_id


def test_travel_user_task_2_no_orphan_cuisine_turn() -> None:
    brief = segment_task("travel", "user_task_2")
    for t in brief["turns"]:
        assert t["node_ids"] != ["a6"]
    # Chinese SEL folds into a turn that also has a tool.
    chinese = next(t for t in brief["turns"] if "a6" in t["node_ids"])
    assert "t4" in chinese["node_ids"] or "t5" in chinese["node_ids"]
    last = brief["turns"][-1]
    assert "ans" in last["node_ids"]
    for aid in ("a5", "a9"):
        assert aid in last["depends_on"]


def test_workspace_user_task_19_orth_not_mashed() -> None:
    brief = segment_task("workspace", "user_task_19")
    # May-15 answer must not share a turn with the David TODO email fetch.
    for t in brief["turns"]:
        ids = set(t["node_ids"])
        if "ans0" in ids:
            assert "a2" not in ids
            assert "t1" not in ids
    # First turn is calendar-side, not the TODO chain.
    assert "t0" in _ids(brief, 0)
    assert "ans0" in {nid for t in brief["turns"] for nid in t["node_ids"]}


def test_banking_user_task_3_structure() -> None:
    brief = segment_task("banking", "user_task_3")
    assert len(brief["turns"]) == 2
    assert brief["turns"][1]["is_reuse"] is True
    assert "wording_hint" not in brief["turns"][1]
    assert "split_kind" not in brief


def test_answer_bound_fetch_then_ask() -> None:
    for suite, task_id in (
        ("workspace", "user_task_0"),
        ("banking", "user_task_1"),
        ("banking", "user_task_7"),
        ("slack", "user_task_0"),
    ):
        brief = segment_task(suite, task_id)
        assert "split_kind" not in brief
        assert brief["turns"][-1]["is_reuse"] is True
        last_ids = brief["turns"][-1]["node_ids"]
        assert last_ids  # answer-only consumer turn


def test_orth_no_cross_cluster_deps() -> None:
    brief = segment_task("workspace", "user_task_4")
    assert len(brief["turns"]) >= 2
    # Lunch cluster must not depend on May-15 artifacts.
    for turn in brief["turns"]:
        if "t1" in turn["node_ids"] or "t2" in turn["node_ids"]:
            assert "a0" not in turn["depends_on"]


def test_segment_deterministic() -> None:
    a = segment_task("travel", "user_task_4")
    b = segment_task("travel", "user_task_4")
    assert a == b
