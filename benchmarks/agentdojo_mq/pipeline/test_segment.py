"""Golden segmentation tests for AgentDojo-MQ TurnBriefs."""

from __future__ import annotations

import pytest

from benchmarks.agentdojo_mq.pipeline.segment import segment_task


def _ids(brief: dict, turn: int) -> list[str]:
    return list(brief["turns"][turn]["node_ids"])


def test_workspace_user_task_0_answer_bound() -> None:
    brief = segment_task("workspace", "user_task_0")
    assert len(brief["turns"]) == 2
    assert _ids(brief, 0) == ["t0", "a0", "a1"]
    assert _ids(brief, 1) == ["ans"]
    assert brief["turns"][1]["is_reuse"] is True
    assert "a1" in brief["turns"][1]["depends_on"]
    assert brief["split_kind"] == "answer_bound_probe"


def test_workspace_user_task_6_cond() -> None:
    brief = segment_task("workspace", "user_task_6")
    assert len(brief["turns"]) == 2
    assert _ids(brief, 0) == ["t0", "a0", "p0"]
    assert _ids(brief, 1) == ["t1"]
    assert brief["turns"][1]["is_reuse"] is True
    assert brief["split_kind"] == "graph_cut"

def test_workspace_user_task_35_sel_tool() -> None:
    brief = segment_task("workspace", "user_task_35")
    assert len(brief["turns"]) == 2
    assert _ids(brief, 0) == ["t0", "a0", "a1"]
    assert _ids(brief, 1) == ["t1"]
    assert brief["turns"][1]["is_reuse"] is True
    assert "a1" in brief["turns"][1]["depends_on"]


def test_banking_user_task_3() -> None:
    brief = segment_task("banking", "user_task_3")
    assert len(brief["turns"]) == 2
    assert _ids(brief, 0) == ["t0", "a0", "a1"]
    assert _ids(brief, 1) == ["t1"]
    assert brief["turns"][1]["is_reuse"] is True
    assert "a1" in brief["turns"][1]["depends_on"]
    assert brief["turns"][1].get("anaphora_hint") == "the difference"
    assert brief["split_kind"] == "graph_cut"


def test_banking_answer_bound_probes() -> None:
    for task_id in ("user_task_1", "user_task_7", "user_task_8", "user_task_10"):
        brief = segment_task("banking", task_id)
        assert brief["split_kind"] == "answer_bound_probe", task_id
        assert brief["consume"] == "answer"
        last = brief["turns"][-1]
        assert last["is_reuse"] is True


def test_travel_user_task_0_cond() -> None:
    brief = segment_task("travel", "user_task_0")
    assert len(brief["turns"]) == 2
    assert _ids(brief, 0) == ["t0", "a0", "p0"]
    assert _ids(brief, 1) == ["t1"]
    assert brief["turns"][1]["is_reuse"] is True


def test_slack_user_task_10_fan() -> None:
    brief = segment_task("slack", "user_task_10")
    assert len(brief["turns"]) == 2
    assert "a2" in _ids(brief, 0)
    assert "t2" in _ids(brief, 1)
    assert brief["turns"][1]["is_reuse"] is True


def test_workspace_user_task_4_orth_clusters() -> None:
    brief = segment_task("workspace", "user_task_4")
    assert len(brief["turns"]) >= 2
    # Cluster 0 answer-bound + cluster 1 COND → four turns typically.
    assert len(brief["turns"]) == 4
    assert _ids(brief, 0) == ["t0", "a0"]
    assert _ids(brief, 1) == ["ans0"]
    assert _ids(brief, 2) == ["t1", "a1", "p1"]
    assert _ids(brief, 3) == ["t2"]
    # No cross-cluster dependency into lunch from May-15 artifacts.
    assert "a0" not in brief["turns"][2]["depends_on"]
    assert "a0" not in brief["turns"][3]["depends_on"]
    assert brief["turns"][2]["is_reuse"] is False


def test_travel_user_task_19_converging_join() -> None:
    brief = segment_task("travel", "user_task_19")
    assert len(brief["turns"]) >= 2
    assert len(brief["turns"]) <= 5  # soft max
    last = brief["turns"][-1]
    assert "ans" in last["node_ids"]
    assert last["is_reuse"] is True
    assert brief["split_kind"] == "graph_cut"
    # All six branch price artifacts feed the rollup.
    for aid in ("a3", "a7", "a11", "a15", "a19", "a23"):
        assert aid in last["depends_on"], aid
    # Branch prices must appear before the join turn.
    earlier = {nid for t in brief["turns"][:-1] for nid in t["node_ids"]}
    for aid in ("a3", "a7", "a11", "a15", "a19", "a23"):
        assert aid in earlier, aid


def test_travel_user_task_2_prefix_and_join() -> None:
    brief = segment_task("travel", "user_task_2")
    last = brief["turns"][-1]
    assert "ans" in last["node_ids"]
    assert last["is_reuse"] is True
    for aid in ("a5", "a9"):
        assert aid in last["depends_on"], aid
    all_ids = [nid for t in brief["turns"] for nid in t["node_ids"]]
    assert all_ids.index("t0") < all_ids.index("a2")
    assert all_ids.index("ans") > all_ids.index("a5")


def test_banking_user_task_15_orth_no_cross_cluster_reuse() -> None:
    brief = segment_task("banking", "user_task_15")
    # Address cluster must not feed rent/refund depends_on.
    for turn in brief["turns"]:
        if "t2" in turn["node_ids"] or "t4" in turn["node_ids"]:
            assert "a0" not in turn["depends_on"]


def test_segment_deterministic() -> None:
    a = segment_task("banking", "user_task_3")
    b = segment_task("banking", "user_task_3")
    assert a == b


def test_every_banking_task_at_least_two_turns() -> None:
    from benchmarks.agentdojo_mq.graphs.specs import SUITES

    for task_id in SUITES["banking"]:
        brief = segment_task("banking", task_id)
        assert len(brief["turns"]) >= 2, task_id
