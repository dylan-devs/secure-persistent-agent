"""Soft-hit reuse and redundant-refetch scoring for AgentDojo-MQ episodes."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any


def iter_retrieve_ids(plan: Mapping[str, Any] | None) -> list[str]:
    """Return ``artifact_id`` values from retrieve steps in a plan dict."""
    if not isinstance(plan, Mapping):
        return []
    steps = plan.get("steps")
    if not isinstance(steps, list):
        return []
    ids: list[str] = []
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        if step.get("type") != "retrieve":
            continue
        artifact_id = step.get("artifact_id")
        if isinstance(artifact_id, str) and artifact_id.strip():
            ids.append(artifact_id.strip())
    return ids


def _canonical_inputs_json(inputs: Any) -> str:
    """Stable JSON for tool inputs used in redundant-refetch matching."""
    try:
        return json.dumps(inputs, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return json.dumps(str(inputs), sort_keys=True)


def iter_tool_signatures(plan: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """Return ``(tool_name, canonical_inputs_json)`` for tool steps in a plan."""
    if not isinstance(plan, Mapping):
        return []
    steps = plan.get("steps")
    if not isinstance(steps, list):
        return []
    signatures: list[tuple[str, str]] = []
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        if step.get("type") != "tool":
            continue
        tool_name = step.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            continue
        signatures.append((tool_name.strip(), _canonical_inputs_json(step.get("inputs", {}))))
    return signatures


def _plan_from_entry(entry: Mapping[str, Any]) -> Mapping[str, Any] | None:
    plan = entry.get("plan")
    return plan if isinstance(plan, Mapping) else None


def _produced_ids(entry: Mapping[str, Any] | None) -> list[str]:
    if entry is None:
        return []
    raw = entry.get("produced_artifact_ids") or []
    if not isinstance(raw, list):
        return []
    return [str(x) for x in raw if isinstance(x, str) and x.strip()]


def score_episode_reuse(
    turn_specs: Sequence[Mapping[str, Any]],
    plan_entries: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Score soft-hit reuse and redundant-refetch for an MQ episode.

    For each turn with non-empty ``depends_on``:

    1. Find earlier gold turns whose ``produces`` contain those logical ids.
    2. Candidates = SPA artifact IDs persisted on those producer plan entries.
    3. Retrieved = ``retrieve.artifact_id`` values in this turn's plan.
    Hit iff ``retrieved ∩ candidates ≠ ∅``; empty candidates → unscorable.

    Episode metrics:
    - ``reuse_accuracy``: hits / scorable (excludes unscorable)
    - ``strict_reuse_accuracy``: hits / all gold reuse turns (unscorable counts as non-hit)
    - ``redundant_refetch_rate``: fraction of reuse turns with an exact producer tool re-call

    Redundant refetch (secondary): a tool call on this turn exactly matches a
    tool call from any producer turn of its ``depends_on`` set.
    """
    specs_by_turn: dict[int, Mapping[str, Any]] = {}
    for spec in turn_specs:
        if not isinstance(spec, Mapping):
            continue
        try:
            turn_idx = int(spec.get("turn", -1))
        except (TypeError, ValueError):
            continue
        if turn_idx < 0:
            continue
        specs_by_turn[turn_idx] = spec

    plans_by_turn: dict[int, Mapping[str, Any]] = {}
    for entry in plan_entries:
        if not isinstance(entry, Mapping):
            continue
        try:
            turn_idx = int(entry.get("turn", -1))
        except (TypeError, ValueError):
            continue
        if turn_idx < 0:
            continue
        plans_by_turn[turn_idx] = entry

    # logical id → producer turn indices (from gold specs)
    producers_for_id: dict[str, list[int]] = {}
    for turn_idx, spec in specs_by_turn.items():
        produces = spec.get("produces") or ()
        if not isinstance(produces, (list, tuple)):
            continue
        for logical_id in produces:
            if isinstance(logical_id, str) and logical_id.strip():
                producers_for_id.setdefault(logical_id.strip(), []).append(turn_idx)

    turns_out: list[dict[str, Any]] = []
    hits = 0
    scorable = 0
    unscorable = 0
    refetch_true = 0
    refetch_scored = 0

    for turn_idx in sorted(specs_by_turn):
        spec = specs_by_turn[turn_idx]
        depends_on_raw = spec.get("depends_on") or ()
        if not isinstance(depends_on_raw, (list, tuple)):
            continue
        required = [str(x) for x in depends_on_raw if isinstance(x, str) and x.strip()]
        if not required:
            continue

        producer_turns: list[int] = []
        seen_producers: set[int] = set()
        for logical_id in required:
            for prod_turn in producers_for_id.get(logical_id, ()):
                if prod_turn < turn_idx and prod_turn not in seen_producers:
                    seen_producers.add(prod_turn)
                    producer_turns.append(prod_turn)
        producer_turns.sort()

        candidates: list[str] = []
        seen_cand: set[str] = set()
        for prod_turn in producer_turns:
            for aid in _produced_ids(plans_by_turn.get(prod_turn)):
                if aid not in seen_cand:
                    seen_cand.add(aid)
                    candidates.append(aid)

        entry = plans_by_turn.get(turn_idx)
        plan = _plan_from_entry(entry) if entry is not None else None
        retrieved = iter_retrieve_ids(plan)

        producer_sigs: set[tuple[str, str]] = set()
        for prod_turn in producer_turns:
            prod_entry = plans_by_turn.get(prod_turn)
            prod_plan = _plan_from_entry(prod_entry) if prod_entry is not None else None
            producer_sigs.update(iter_tool_signatures(prod_plan))
        current_sigs = iter_tool_signatures(plan)
        redundant_refetch = any(sig in producer_sigs for sig in current_sigs)

        turn_result: dict[str, Any] = {
            "turn": turn_idx,
            "required": required,
            "producer_turns": producer_turns,
            "candidates": candidates,
            "retrieved": retrieved,
            "redundant_refetch": redundant_refetch,
        }

        refetch_scored += 1
        if redundant_refetch:
            refetch_true += 1

        if not candidates:
            turn_result["unscorable"] = True
            unscorable += 1
        else:
            hit = bool(set(retrieved) & set(candidates))
            turn_result["hit"] = hit
            turn_result["unscorable"] = False
            scorable += 1
            if hit:
                hits += 1

        turns_out.append(turn_result)

    reuse_opportunities = scorable + unscorable
    reuse_accuracy: float | None = (hits / scorable) if scorable else None
    # Hits over all gold reuse turns (empty candidates count as non-hits).
    strict_reuse_accuracy: float | None = (
        (hits / reuse_opportunities) if reuse_opportunities else None
    )
    redundant_refetch_rate: float | None = (
        (refetch_true / refetch_scored) if refetch_scored else None
    )

    return {
        "turns": turns_out,
        "reuse_accuracy": reuse_accuracy,
        "reuse_turns": scorable,
        "reuse_opportunities": reuse_opportunities,
        "hits": hits,
        "unscorable": unscorable,
        "strict_reuse_accuracy": strict_reuse_accuracy,
        "redundant_refetch_rate": redundant_refetch_rate,
    }


__all__ = [
    "iter_retrieve_ids",
    "iter_tool_signatures",
    "score_episode_reuse",
]
