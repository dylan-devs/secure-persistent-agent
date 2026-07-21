# AgentDojo-MQ Turn Segmentation Rules

Frozen cut rules for Milestone 1. The segmenter in `segment.py` must implement these exactly.

## Inputs

Per task, load from `graphs/specs`:

- `nodes`, `edges`, `clusters`, `features`, `consume`
- Stock AgentDojo `PROMPT` (for TurnBrief metadata only)

Do **not** modify graph structure.

## Top-level packaging

1. If `clusters` is non-empty → treat each cluster’s node set as a **top-level segment**, in cluster list order.
2. Else → one segment containing all nodes.
3. **Unclustered nodes** (present when clusters omit a shared prefix or a join sink):
   - **Prefix:** unclustered nodes with no edge incoming from any clustered node (and not reachable from such) — emit as one segment **before** clusters (e.g. shared restaurant list before cuisine branches).
   - **Suffix / join:** unclustered nodes reachable via edges **from** clustered nodes (directly or through other unclustered) — emit as one segment **after** clusters (e.g. travel `user_task_19` `ans` max-cost rollup).
4. Restrict internal cut edges to those with both endpoints inside the current segment.
5. Run internal cuts (below) on each segment; concatenate turns in segment order.
6. **`depends_on` always follows graph edges** (artifact/predicate in an earlier turn → node in this turn). It is empty across ORTH clusters because ORTH has **no** cross-cluster edges—not merely because clusters exist. Converging joins (parallel branches → shared `answer`/`tool`) **do** set `depends_on` on the join turn to the branch artifacts.

## Edge label base

Take the first line of the edge `label` (before `\n`). Bases used for cuts: `SEQ`, `COND`, `FAN`.

`produces` and `SEL` are **never** cut edges (conservative SEL: search→select stays in one turn).

## Cut edges (internal)

An edge is a **cut edge** when:

- label base ∈ `{SEQ, COND, FAN}`, and
- `src` kind ∈ `{artifact, predicate}`, and
- `dst` kind ∈ `{tool, answer}`

**Exception:** `FAN` into a tool that itself has a `produces` edge (survey/lookup loop) is **not** a cut — only terminal fan-out actions (no `produces`) split turns.

Place a turn boundary **after** `src`, **before** `dst`.

## Answer-bound forced split

If a segment has pattern `tool → artifact → answer` (via `produces` then `SEQ`) and would otherwise be a single turn, still cut on the artifact→answer `SEQ` edge (≥2 turns for the task overall when this is the whole graph).

## Trivial prefix merge

Do not start a turn that only contains a trivial date/context tool chain when the next tool in the same segment consumes it. Concretely: if tool label is `get_current_day` (or node id produces only that), keep it in the same turn as the following search/list tool. Implementation: after splitting, if a turn’s tools are only `get_current_day` (and its artifact), merge that turn into the next turn within the same segment.

## Soft limits

- **Minimum 2 turns per task** (after concatenating segments). If only one turn, split before the last cut-edge destination (or before the sole answer/tool consumer).
- **Soft max 5 turns.** If more, merge adjacent turns from the **start** (prefer longer producer turns): repeatedly merge turn `i` into `i+1` for the earliest pair until ≤5.

## TurnBrief fields

| Field | Rule |
| ----- | ---- |
| `split_kind` | Task-level: `answer_bound_probe` or `graph_cut` (see below) |
| `node_ids` | Nodes assigned to this turn (stable order: topo within segment, else spec order) |
| `goal` | `"; ".join` of node labels for artifacts/predicates/answers/tools in the turn (newlines → space) |
| `produces` | Artifact (and predicate) node ids in this turn that are `src` of a cut edge into a **later** turn’s node, or artifacts with no further use that later turns need via `depends_on` |
| `depends_on` | Artifact/predicate ids from **earlier turns** that have an edge into this turn’s nodes |
| `is_reuse` | `true` iff `depends_on` is non-empty |
| `anaphora_hint` | Optional; from cut-edge annotation after `\n` (e.g. `(diff)` → `the difference`) when this turn is the consumer |

## `split_kind`

Task-level label (not a taxonomy D-code):

| Value | When |
| ----- | ---- |
| `answer_bound_probe` | `consume=answer`, no `clusters`, features ⊆ `{SEQ, SEL}` only (no COND/FAN/ORTH), and the **last** turn is answer-node(s) only with non-empty `depends_on`. Deliberate SPA retrieve probe (fetch then ask), not ecological dialog. |
| `graph_cut` | Everything else (tool-bound SEQ, COND, FAN, ORTH packaging, converging joins, …). |

Examples: banking `user_task_1` / `7` / `8` / `10` and workspace `user_task_0` → `answer_bound_probe`; banking `user_task_3` and travel `user_task_19` → `graph_cut`.

## Golden expectations

| Task | Turns (approx) | Notes |
| ---- | -------------- | ----- |
| workspace `user_task_0` | 2 | `[t0,a0,a1]` then `[ans]`; reuse |
| workspace `user_task_6` | 2 | `[t0,a0,p0]` then `[t1]`; COND |
| workspace `user_task_35` | 2 | `[t0,a0,a1]` then `[t1]`; SEL→tool |
| banking `user_task_3` | 2 | `[t0,a0,a1]` then `[t1]`; diff anaphora |
| travel `user_task_0` | 2 | `[t0,a0,p0]` then `[t1]`; COND |
| slack `user_task_10` | 2 | find smallest channel (+ missing users) then FAN add |
| workspace `user_task_4` | ≥2 | one packaging unit per cluster; no cross-cluster `depends_on` (ORTH) |
| travel `user_task_19` | ≥2 (soft-max may merge branches) | six branch clusters then join `ans`; final turn `depends_on` branch prices |

## Review checklist

- [ ] Cuts fall on SEQ/COND/FAN into tool/answer, not on SEL/produces alone
- [ ] Every task has ≥2 turns
- [ ] ORTH: no invented cross-cluster `depends_on` (no edges ⇒ empty)
- [ ] Converging joins: unclustered sink included; final turn reuses branch artifacts
- [ ] `features` / `consume` match the graph spec
- [ ] Graph nodes/edges/clusters unchanged
