"""Segmentation invariants for AgentDojo-MQ TurnBriefs."""

from __future__ import annotations

import pytest

from benchmarks.agentdojo_mq.graphs.specs import SUITES
from benchmarks.agentdojo_mq.pipeline.segment import segment_task


def _nodes(suite: str, task_id: str) -> dict:
    return {n["id"]: n for n in SUITES[suite][task_id]["nodes"]}


@pytest.mark.parametrize("suite", sorted(SUITES))
def test_every_task_min_two_turns_and_invariants(suite: str) -> None:
    for task_id in SUITES[suite]:
        brief = segment_task(suite, task_id)
        assert len(brief["turns"]) >= 2, f"{suite}/{task_id}"
        nodes = _nodes(suite, task_id)
        edges = SUITES[suite][task_id]["edges"]

        for t in brief["turns"]:
            kinds = {nodes[nid]["kind"] for nid in t["node_ids"] if nid in nodes}
            assert kinds - {"artifact", "predicate"}, (
                f"{suite}/{task_id} turn {t['turn']} is artifact-only: {t['node_ids']}"
            )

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

        for t in brief["turns"]:
            assert t["is_reuse"] is bool(t["depends_on"])


def test_segment_deterministic() -> None:
    a = segment_task("travel", "user_task_4")
    b = segment_task("travel", "user_task_4")
    assert a == b
