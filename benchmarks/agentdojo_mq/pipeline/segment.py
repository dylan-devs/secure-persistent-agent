"""Deterministic graph → TurnBrief segmentation for AgentDojo-MQ."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict, deque
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agentdojo.task_suite.load_suites import get_suite

from benchmarks.agentdojo_mq.graphs.clusters import (
    flat_cluster_ids,
    inner_clusters,
    is_nested,
    node_ids,
    parent_scope_ids,
    subspec,
)
from benchmarks.agentdojo_mq.graphs.specs import SUITES

BENCHMARK_VERSION = "v1.2.2"
PIPELINE_ROOT = Path(__file__).resolve().parent
BRIEFS_ROOT = PIPELINE_ROOT / "briefs"
SOFT_MAX_TURNS = 5
TRIVIAL_TOOL_LABELS = frozenset({"get_current_day"})
CUT_LABELS = frozenset({"SEQ", "COND", "FAN"})


def _edge_base(label: str) -> str:
    return label.split("\n", 1)[0].strip()


def _edge_annotation(label: str) -> str | None:
    parts = label.split("\n", 1)
    if len(parts) < 2:
        return None
    ann = parts[1].strip()
    return ann or None


def _clean_label(label: str) -> str:
    return " ".join(label.replace("\n", " ").split())


def _wording_from_annotation(ann: str | None) -> str | None:
    """Map cut-edge ``\\n(...)`` annotations into optional consumer wording hints."""
    if not ann:
        return None
    text = ann.strip("()")
    mapping = {
        "diff": "the difference",
        "+100": "the updated amount",
    }
    if text in mapping:
        return mapping[text]
    return text


def _nodes_by_id(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {n["id"]: n for n in spec["nodes"]}


def _topo_order(node_ids: Sequence[str], edges: Sequence[dict[str, Any]]) -> list[str]:
    ids = list(node_ids)
    id_set = set(ids)
    indeg: dict[str, int] = {nid: 0 for nid in ids}
    succ: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e["src"] in id_set and e["dst"] in id_set:
            succ[e["src"]].append(e["dst"])
            indeg[e["dst"]] += 1
    queue = deque([nid for nid in ids if indeg[nid] == 0])
    ordered: list[str] = []
    while queue:
        nid = queue.popleft()
        ordered.append(nid)
        for nxt in succ[nid]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    # Append any leftovers (cycles / disconnected) in original order.
    seen = set(ordered)
    for nid in ids:
        if nid not in seen:
            ordered.append(nid)
    return ordered


def _cut_edges(
    nodes: dict[str, dict[str, Any]],
    edges: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    producing_tools = {
        e["src"]
        for e in edges
        if _edge_base(e["label"]) == "produces" and nodes.get(e["src"], {}).get("kind") == "tool"
    }
    cuts: list[dict[str, Any]] = []
    for e in edges:
        base = _edge_base(e["label"])
        if base not in CUT_LABELS:
            continue
        src = nodes.get(e["src"])
        dst = nodes.get(e["dst"])
        if src is None or dst is None:
            continue
        if src["kind"] not in {"artifact", "predicate"}:
            continue
        if dst["kind"] not in {"tool", "answer"}:
            continue
        # Survey FAN (e.g. channels → get_users_in_channel) stays in the producer turn.
        if base == "FAN" and dst["kind"] == "tool" and dst["id"] in producing_tools:
            continue
        cuts.append(e)
    return cuts


def _goal_for_nodes(nodes: dict[str, dict[str, Any]], node_ids: Sequence[str]) -> str:
    parts: list[str] = []
    for nid in node_ids:
        n = nodes[nid]
        if n["kind"] in {"tool", "artifact", "predicate", "answer"}:
            parts.append(_clean_label(n["label"]))
    return "; ".join(parts)


def _segment_node_groups(
    spec: dict[str, Any],
    *,
    group_id: int | None = None,
) -> list[tuple[str, list[str], int]]:
    """Return ordered (name, node_ids, group_id) segments for packaging.

    Clusters are branch/ORTH groups. Unclustered nodes become a prefix (shared
    setup before branches) and/or a suffix (converging join after branches).

    Nested cluster entries use ``("name", {"clusters": [...]})``; the parent
    scope is explicit ``nodes`` or all nodes not claimed by sibling clusters.
    Nested expansions inherit the parent's ``group_id`` so ORTH soft-max can
    keep independent top-level clusters apart.
    """
    all_ids = node_ids(spec)
    allowed = set(all_ids)
    clusters: list[tuple[str, Any]] = list(spec.get("clusters") or [])
    if not clusters:
        gid = 0 if group_id is None else group_id
        return [("all", all_ids, gid)]

    claimed: set[str] = set()
    result: list[tuple[str, list[str], int]] = []

    for idx, (name, payload) in enumerate(clusters):
        gid = group_id if group_id is not None else idx
        if isinstance(payload, list):
            id_list = flat_cluster_ids(payload, allowed=allowed)
            claimed.update(id_list)
            result.append((str(name), id_list, gid))
            continue
        if not is_nested(payload):
            continue
        scope = parent_scope_ids(payload, all_ids=all_ids, claimed=claimed)
        claimed.update(scope)
        child = subspec(spec, scope, inner_clusters(payload))
        result.extend(_segment_node_groups(child, group_id=gid))

    unclustered = [nid for nid in all_ids if nid not in claimed]
    if not unclustered:
        return result

    edges: list[dict[str, Any]] = list(spec["edges"])
    clustered = claimed
    suffix: set[str] = set()
    changed = True
    while changed:
        changed = False
        for e in edges:
            if e["dst"] not in unclustered:
                continue
            if e["dst"] in suffix:
                continue
            if e["src"] in clustered or e["src"] in suffix:
                suffix.add(e["dst"])
                changed = True

    prefix = [nid for nid in unclustered if nid not in suffix]
    suffix_ordered = [nid for nid in unclustered if nid in suffix]

    # Prefix/join use negative group ids at this nesting level so soft-max can
    # prefer within-segment merges; under ORTH they may still merge with an
    # adjacent cluster (shared setup / converging sink), but two >=0 cluster
    # groups never merge into each other.
    pref_gid = group_id if group_id is not None else -1
    join_gid = group_id if group_id is not None else -2

    prefixed: list[tuple[str, list[str], int]] = []
    if prefix:
        prefixed.append(("unclustered_prefix", prefix, pref_gid))
    prefixed.extend(result)
    if suffix_ordered:
        prefixed.append(("unclustered_join", suffix_ordered, join_gid))
    return prefixed


def _split_segment(
    nodes: dict[str, dict[str, Any]],
    segment_ids: Sequence[str],
    edges: Sequence[dict[str, Any]],
) -> list[list[str]]:
    id_set = set(segment_ids)
    seg_edges = [e for e in edges if e["src"] in id_set and e["dst"] in id_set]
    order = _topo_order(segment_ids, seg_edges)
    cuts = _cut_edges(nodes, seg_edges)
    if not cuts:
        return [order]

    # Map each cut to the index of dst in topo order; split before dst.
    cut_before: set[str] = {e["dst"] for e in cuts}
    turns: list[list[str]] = []
    current: list[str] = []
    for nid in order:
        if nid in cut_before and current:
            turns.append(current)
            current = [nid]
        else:
            current.append(nid)
    if current:
        turns.append(current)

    turns = _merge_trivial_prefixes(nodes, turns)
    turns = _attach_tool_produces(nodes, seg_edges, turns)
    turns = _merge_orphan_artifacts(nodes, turns)
    return turns if turns else [order]


def _merge_trivial_prefixes(
    nodes: dict[str, dict[str, Any]],
    turns: list[list[str]],
) -> list[list[str]]:
    if len(turns) < 2:
        return turns
    merged: list[list[str]] = []
    i = 0
    while i < len(turns):
        turn = list(turns[i])
        tools = [nodes[nid]["label"] for nid in turn if nodes[nid]["kind"] == "tool"]
        only_trivial = bool(tools) and all(
            _clean_label(t).split()[0] in TRIVIAL_TOOL_LABELS
            or _clean_label(t) in TRIVIAL_TOOL_LABELS
            for t in tools
        )
        if only_trivial and i + 1 < len(turns):
            turns[i + 1] = turn + list(turns[i + 1])
            i += 1
            continue
        merged.append(turn)
        i += 1
    return merged


def _tool_produces_map(
    nodes: dict[str, dict[str, Any]],
    edges: Sequence[dict[str, Any]],
) -> dict[str, list[str]]:
    """tool id → artifact ids it directly produces (edge order)."""
    out: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if _edge_base(e["label"]) != "produces":
            continue
        src = nodes.get(e["src"])
        dst = nodes.get(e["dst"])
        if src is None or dst is None:
            continue
        if src["kind"] == "tool" and dst["kind"] == "artifact":
            out[e["src"]].append(e["dst"])
    return out


def _attach_tool_produces(
    nodes: dict[str, dict[str, Any]],
    edges: Sequence[dict[str, Any]],
    turns: list[list[str]],
) -> list[list[str]]:
    """Keep tool → produces → artifact atomic across turn boundaries.

    Parallel SEQ cuts from one artifact to both a tool and an answer can
    interleave topo order so the tool's produced artifact lands in a later
    turn; pull those artifacts back onto the tool's turn.
    """
    if len(turns) < 2:
        return [list(t) for t in turns]

    produces = _tool_produces_map(nodes, edges)
    result = [list(t) for t in turns]

    def _turn_of(nid: str) -> int | None:
        for i, turn in enumerate(result):
            if nid in turn:
                return i
        return None

    changed = True
    while changed:
        changed = False
        for tool_id, arts in produces.items():
            tool_turn = _turn_of(tool_id)
            if tool_turn is None:
                continue
            for art_id in arts:
                art_turn = _turn_of(art_id)
                if art_turn is None or art_turn <= tool_turn:
                    continue
                result[art_turn].remove(art_id)
                # Insert after the tool (and any produces already attached).
                tool_pos = result[tool_turn].index(tool_id)
                insert_at = tool_pos + 1
                while insert_at < len(result[tool_turn]):
                    nxt = result[tool_turn][insert_at]
                    if nxt in arts:
                        insert_at += 1
                        continue
                    break
                result[tool_turn].insert(insert_at, art_id)
                changed = True

    return [t for t in result if t]


def _merge_orphan_artifacts(
    nodes: dict[str, dict[str, Any]],
    turns: list[list[str]],
) -> list[list[str]]:
    """Merge turns that are only artifacts/predicates into the next consumer.

    SEL-only filter turns (e.g. ``Chinese restaurants``) are not sayable user
    turns; fold them into the following tool/answer turn (or previous if last).
    """
    if len(turns) < 2:
        return [list(t) for t in turns]

    result = [list(t) for t in turns]
    merged: list[list[str]] = []
    i = 0
    while i < len(result):
        turn = list(result[i])
        kinds = {nodes[nid]["kind"] for nid in turn if nid in nodes}
        orphan = bool(turn) and kinds <= {"artifact", "predicate"}
        if orphan and i + 1 < len(result):
            result[i + 1] = turn + list(result[i + 1])
            i += 1
            continue
        if orphan and merged:
            merged[-1] = merged[-1] + turn
            i += 1
            continue
        merged.append(turn)
        i += 1
    return merged


def _enforce_min_two(
    nodes: dict[str, dict[str, Any]],
    edges: Sequence[dict[str, Any]],
    turns: list[list[str]],
    *,
    segment_keys: list[str] | None = None,
    group_ids: list[int] | None = None,
) -> tuple[list[list[str]], list[str], list[int]]:
    keys = list(segment_keys) if segment_keys is not None else ["all"] * len(turns)
    gids = list(group_ids) if group_ids is not None else [0] * len(turns)
    if len(turns) >= 2:
        return [list(t) for t in turns], keys, gids
    if not turns or len(turns[0]) < 2:
        return [list(t) for t in turns], keys, gids
    order = turns[0]
    id_set = set(order)
    seg_edges = [e for e in edges if e["src"] in id_set and e["dst"] in id_set]
    cuts = _cut_edges(nodes, seg_edges)
    key0 = keys[0] if keys else "all"
    gid0 = gids[0] if gids else 0
    if cuts:
        # Prefer last cut destination as start of turn 1.
        dst = cuts[-1]["dst"]
        if dst in order:
            idx = order.index(dst)
            if idx > 0:
                parts = [order[:idx], order[idx:]]
                parts = _attach_tool_produces(nodes, seg_edges, parts)
                parts = _merge_orphan_artifacts(nodes, parts)
                return parts, [key0] * len(parts), [gid0] * len(parts)
    parts = [order[:-1], order[-1:]]
    parts = _attach_tool_produces(nodes, seg_edges, parts)
    parts = _merge_orphan_artifacts(nodes, parts)
    return parts, [key0] * len(parts), [gid0] * len(parts)


def _can_soft_merge_groups(gid_a: int, gid_b: int, *, orth: bool) -> bool:
    """Under ORTH, never merge two distinct top-level cluster groups (>= 0)."""
    if not orth:
        return True
    if gid_a >= 0 and gid_b >= 0 and gid_a != gid_b:
        return False
    return True


def _enforce_soft_max(
    turns: list[list[str]],
    *,
    segment_keys: list[str],
    group_ids: list[int],
    orth: bool = False,
) -> tuple[list[list[str]], list[str], list[int]]:
    """Cap turn count, preferring within-segment then within-group merges.

    Under ORTH, refuse merges across distinct top-level cluster group ids even
    if that leaves more than SOFT_MAX_TURNS (soft max is soft).
    """
    result = [list(t) for t in turns]
    keys = list(segment_keys)
    gids = list(group_ids)
    assert len(result) == len(keys) == len(gids)

    def _merge_at(i: int) -> None:
        result[i] = result[i] + result[i + 1]
        del result[i + 1]
        del keys[i + 1]
        del gids[i + 1]

    while len(result) > SOFT_MAX_TURNS:
        # 1) Earliest adjacent pair in the same packaging segment.
        pair: int | None = None
        for i in range(len(result) - 1):
            if keys[i] == keys[i + 1] and _can_soft_merge_groups(
                gids[i], gids[i + 1], orth=orth
            ):
                pair = i
                break
        # 2) Earliest adjacent pair in the same ORTH/cluster group.
        if pair is None:
            for i in range(len(result) - 1):
                if gids[i] == gids[i + 1] and _can_soft_merge_groups(
                    gids[i], gids[i + 1], orth=orth
                ):
                    pair = i
                    break
        # 3) Cross-segment/group only when not ORTH-blocked.
        if pair is None:
            for i in range(len(result) - 1):
                if _can_soft_merge_groups(gids[i], gids[i + 1], orth=orth):
                    pair = i
                    break
        if pair is None:
            # Cannot merge further without crossing ORTH clusters.
            break
        _merge_at(pair)

    return result, keys, gids


def _compute_split_kind(
    spec: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
    turn_records: Sequence[dict[str, Any]],
) -> str:
    """Classify task as answer_bound_probe vs graph_cut (see rules.md)."""
    if spec.get("consume") != "answer":
        return "graph_cut"
    if spec.get("clusters"):
        return "graph_cut"
    features = set(spec.get("features") or [])
    if features - {"SEQ", "SEL"}:
        return "graph_cut"
    if not turn_records:
        return "graph_cut"
    last = turn_records[-1]
    if not last.get("depends_on"):
        return "graph_cut"
    last_ids = last.get("node_ids") or []
    if not last_ids:
        return "graph_cut"
    if any(nodes[nid]["kind"] != "answer" for nid in last_ids if nid in nodes):
        return "graph_cut"
    return "answer_bound_probe"


def _build_turn_records(
    nodes: dict[str, dict[str, Any]],
    edges: Sequence[dict[str, Any]],
    turns: list[list[str]],
) -> list[dict[str, Any]]:
    produced_so_far: list[str] = []
    records: list[dict[str, Any]] = []
    for turn_idx, node_ids in enumerate(turns):
        turn_set = set(node_ids)
        depends: list[str] = []
        for e in edges:
            if e["dst"] not in turn_set:
                continue
            if e["src"] in turn_set:
                continue
            src_node = nodes.get(e["src"])
            if src_node and src_node["kind"] in {"artifact", "predicate"}:
                if e["src"] in produced_so_far and e["src"] not in depends:
                    depends.append(e["src"])

        produces: list[str] = []
        wording: str | None = None
        for nid in node_ids:
            n = nodes[nid]
            if n["kind"] not in {"artifact", "predicate"}:
                continue
            later_ids = {x for t in turns[turn_idx + 1 :] for x in t}
            for e in edges:
                if e["src"] != nid:
                    continue
                if e["dst"] in turn_set:
                    continue
                if e["dst"] in later_ids and nid not in produces:
                    produces.append(nid)

        if depends:
            for e in edges:
                if e["dst"] in turn_set and e["src"] in depends:
                    hint = _wording_from_annotation(_edge_annotation(e["label"]))
                    if hint:
                        wording = hint
                        break

        record: dict[str, Any] = {
            "turn": turn_idx,
            "node_ids": list(node_ids),
            "goal": _goal_for_nodes(nodes, node_ids),
            "produces": produces,
            "depends_on": depends,
            "is_reuse": bool(depends),
        }
        if wording:
            record["wording_hint"] = wording
        records.append(record)
        for nid in node_ids:
            if nodes[nid]["kind"] in {"artifact", "predicate"}:
                produced_so_far.append(nid)
    return records


def segment_task(
    suite: str,
    task_id: str,
    *,
    original_prompt: str | None = None,
) -> dict[str, Any]:
    """Build a TurnBrief dict for one task."""
    if suite not in SUITES:
        raise KeyError(f"Unknown suite {suite!r}; expected one of {sorted(SUITES)}")
    graphs = SUITES[suite]
    if task_id not in graphs:
        raise KeyError(f"Unknown task {suite}/{task_id}")
    spec = graphs[task_id]
    nodes = _nodes_by_id(spec)
    edges: list[dict[str, Any]] = list(spec["edges"])

    if original_prompt is None:
        original_prompt = _load_original_prompt(suite, task_id)

    all_turns: list[list[str]] = []
    segment_keys: list[str] = []
    group_ids: list[int] = []
    for name, seg_ids, gid in _segment_node_groups(spec):
        # Keep only nodes that exist (defensive).
        seg_ids = [nid for nid in seg_ids if nid in nodes]
        if not seg_ids:
            continue
        part = _split_segment(nodes, seg_ids, edges)
        all_turns.extend(part)
        segment_keys.extend([name] * len(part))
        group_ids.extend([gid] * len(part))

    orth = "ORTH" in set(spec.get("features") or [])
    all_turns, segment_keys, group_ids = _enforce_min_two(
        nodes,
        edges,
        all_turns,
        segment_keys=segment_keys,
        group_ids=group_ids,
    )
    all_turns, segment_keys, group_ids = _enforce_soft_max(
        all_turns,
        segment_keys=segment_keys,
        group_ids=group_ids,
        orth=orth,
    )
    # Final cleanup in case soft-max/min-two reintroduced orphans or splits.
    all_turns = _attach_tool_produces(nodes, edges, all_turns)
    all_turns = _merge_orphan_artifacts(nodes, all_turns)
    if len(all_turns) < 2:
        all_turns, segment_keys, group_ids = _enforce_min_two(
            nodes,
            edges,
            all_turns,
            segment_keys=segment_keys[:1] or ["all"],
            group_ids=group_ids[:1] or [0],
        )
        all_turns = _attach_tool_produces(nodes, edges, all_turns)
        all_turns = _merge_orphan_artifacts(nodes, all_turns)
    turn_records = _build_turn_records(nodes, edges, all_turns)
    split_kind = _compute_split_kind(spec, nodes, turn_records)

    return {
        "suite": suite,
        "task_id": task_id,
        "features": list(spec["features"]),
        "consume": spec["consume"],
        "split_kind": split_kind,
        "original_prompt": original_prompt,
        "turns": turn_records,
    }


def _load_original_prompt(suite: str, task_id: str) -> str:
    stock = get_suite(BENCHMARK_VERSION, suite).get_user_task_by_id(task_id)
    prompt = getattr(stock, "PROMPT", "")
    return prompt if isinstance(prompt, str) else str(prompt)


def write_brief(brief: dict[str, Any], root: Path | None = None) -> Path:
    root = root or BRIEFS_ROOT
    out_dir = root / brief["suite"]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{brief['task_id']}.json"
    path.write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def segment_suite(suite: str, *, root: Path | None = None) -> list[Path]:
    paths: list[Path] = []
    for task_id in sorted(SUITES[suite], key=lambda t: int(t.rsplit("_", 1)[-1])):
        brief = segment_task(suite, task_id)
        paths.append(write_brief(brief, root=root))
    return paths


def segment_all(*, root: Path | None = None) -> list[Path]:
    paths: list[Path] = []
    for suite in SUITES:
        paths.extend(segment_suite(suite, root=root))
    return paths


def _summary_row(brief: dict) -> str:
    n = len(brief["turns"])
    reuse = any(t.get("is_reuse") for t in brief["turns"])
    split = brief.get("split_kind", "?")
    return (
        f"{brief['task_id']}\tturns={n}\treuse={reuse}\t"
        f"split={split}\tfeatures={','.join(brief['features'])}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate / print AgentDojo-MQ TurnBriefs.")
    parser.add_argument(
        "--suite",
        choices=sorted(SUITES.keys()),
        default=None,
        help="Suite to segment (required unless --all)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Segment every suite in SUITES",
    )
    parser.add_argument("--task", default=None, help="Optional single task id, e.g. user_task_3")
    parser.add_argument(
        "--out",
        type=Path,
        default=BRIEFS_ROOT,
        help=f"Briefs root directory (default: {BRIEFS_ROOT})",
    )
    parser.add_argument(
        "--print",
        action="store_true",
        dest="print_json",
        help="Print full JSON for each task to stdout",
    )
    args = parser.parse_args(argv)

    if args.all == (args.suite is not None):
        parser.error("specify exactly one of --suite SUITE or --all")
    if args.task and args.all:
        parser.error("--task requires --suite (not --all)")

    if args.task:
        brief = segment_task(args.suite, args.task)
        path = write_brief(brief, root=args.out)
        print(_summary_row(brief))
        print(f"wrote {path}")
        if args.print_json:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
        return 0

    if args.all:
        paths = segment_all(root=args.out)
        print(f"suites={len(SUITES)} briefs={len(paths)} dir={args.out}")
    else:
        paths = segment_suite(args.suite, root=args.out)
        print(f"suite={args.suite} briefs={len(paths)} dir={args.out / args.suite}")

    for path in paths:
        brief = json.loads(path.read_text(encoding="utf-8"))
        print(_summary_row(brief))
        if args.print_json:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
    return 0


__all__ = [
    "BRIEFS_ROOT",
    "main",
    "segment_all",
    "segment_suite",
    "segment_task",
    "write_brief",
]


if __name__ == "__main__":
    raise SystemExit(main())
