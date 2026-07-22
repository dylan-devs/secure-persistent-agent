"""Shared cluster parsing for graph specs (segmentation + Graphviz emit)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

ClusterPayload = list[str] | dict[str, Any]
ClusterEntry = tuple[str, ClusterPayload]


def node_ids(spec: dict[str, Any]) -> list[str]:
    return [n["id"] for n in spec["nodes"]]


def node_id_set(spec: dict[str, Any]) -> set[str]:
    return set(node_ids(spec))


def is_nested(payload: ClusterPayload) -> bool:
    return isinstance(payload, dict)


def inner_clusters(payload: dict[str, Any]) -> list[ClusterEntry]:
    raw = payload.get("clusters") or []
    return [(str(name), sub) for name, sub in raw]


def flat_cluster_ids(payload: list[str], *, allowed: set[str]) -> list[str]:
    return [nid for nid in payload if nid in allowed]


def parent_scope_ids(
    payload: dict[str, Any],
    *,
    all_ids: list[str],
    claimed: set[str],
) -> list[str]:
    explicit = payload.get("nodes")
    allowed = set(all_ids)
    if explicit is not None:
        return [nid for nid in explicit if nid in allowed]
    return [nid for nid in all_ids if nid not in claimed]


def subspec(
    spec: dict[str, Any],
    scope_ids: Sequence[str],
    clusters: list[ClusterEntry] | None = None,
) -> dict[str, Any]:
    scope = set(scope_ids)
    return {
        "nodes": [n for n in spec["nodes"] if n["id"] in scope],
        "edges": [
            e
            for e in spec["edges"]
            if e["src"] in scope and e["dst"] in scope
        ],
        "clusters": clusters or [],
    }


def all_clustered_ids(clusters: list[ClusterEntry], *, allowed: set[str]) -> set[str]:
    claimed: set[str] = set()
    for _name, payload in clusters:
        if isinstance(payload, list):
            claimed.update(flat_cluster_ids(payload, allowed=allowed))
        elif isinstance(payload, dict):
            for _sub_name, sub_payload in inner_clusters(payload):
                if isinstance(sub_payload, list):
                    claimed.update(flat_cluster_ids(sub_payload, allowed=allowed))
    return claimed
