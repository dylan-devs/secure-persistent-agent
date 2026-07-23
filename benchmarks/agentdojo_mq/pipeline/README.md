# AgentDojo-MQ Task Pipeline

Deterministic **graph → TurnBrief** segmentation, then optional LLM phrasing into natural `PROMPTS`, then codegen into `tasks/{suite}.py`.

## Layout

```
pipeline/
  segment.py               # graph → TurnBrief (CLI: write briefs)
  phrase.py                # CLI: TurnBriefs → generated PROMPTS (OpenAI)
  emit_tasks.py            # CLI: generated PROMPTS → tasks/{suite}.py
  briefs/{suite}/user_task_N.json
  generated/{suite}/user_task_N.json   # after phrasing (model metadata + prompts)
```

## Segment (graph → TurnBrief)

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.segment --suite banking
uv run python -m benchmarks.agentdojo_mq.pipeline.segment --all
```

## Phrase (TurnBrief → natural prompts; calls OpenAI)

Requires `OPENAI_API_KEY` (loaded from `.env` via `load_dotenv()`). Defaults: model `gpt-5.6-terra`, reasoning effort `medium`.

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.phrase --suite banking --model gpt-5.6-terra --reasoning-effort medium
uv run python -m benchmarks.agentdojo_mq.pipeline.phrase --all --model gpt-5.6-terra --reasoning-effort medium
```

Writes `pipeline/generated/{suite}/user_task_*.json`. Does **not** emit `tasks/*.py`.

## Emit MQ task modules

Overwrites `tasks/{suite}.py` from generated JSON only (no merge with hand pilots). Do not hand-edit the output; re-run after re-phrasing.

```bash
uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite banking
uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --all
```

`--all` fails if any suite is missing generated prompts, so only use it once every suite has been phrased.

---

## How segmentation works

`segment.py` turns each per-task dependency graph into an ordered list of turns (a **TurnBrief**). Graph structure is never modified; edge annotations after a newline (e.g. `SEQ\n(diff)`) are for Graphviz only and are not copied into briefs.

### Inputs

Per task, from `graphs/specs`:

- `nodes`, `edges`, `clusters`, `features`, `consume`
- Stock AgentDojo `PROMPT` (TurnBrief metadata only)

### Top-level packaging

1. If `clusters` is non-empty → each cluster’s node set is a **top-level segment**, in cluster list order. Each top-level cluster entry gets a stable **group id** (nested expansions inherit the parent’s group id).
2. Else → one segment containing all nodes.
3. **Unclustered nodes** (present when clusters omit a shared prefix or a join sink):
   - **Prefix:** unclustered nodes with no edge incoming from any clustered node (and not reachable from such) — emitted as one segment **before** clusters (e.g. shared restaurant list before cuisine branches).
   - **Suffix / join:** unclustered nodes reachable via edges **from** clustered nodes (directly or through other unclustered) — emitted as one segment **after** clusters (e.g. travel `user_task_19` `ans` max-cost rollup).
4. Internal cut edges are restricted to those with both endpoints inside the current segment.
5. Internal cuts run on each segment; turns are concatenated in segment order.
6. **`depends_on` always follows graph edges** (artifact/predicate in an earlier turn → node in this turn). It is empty across ORTH clusters because ORTH has **no** cross-cluster edges—not merely because clusters exist. Converging joins (parallel branches → shared `answer`/`tool`) **do** set `depends_on` on the join turn to the branch artifacts.

### Edge label base

The first line of the edge `label` (before `\n`) is the base. Bases used for cuts: `SEQ`, `COND`, `FAN`.

`produces` and `SEL` are **never** cut edges (conservative SEL: search→select stays in one turn).

### Cut edges (internal)

An edge is a **cut edge** when:

- label base ∈ `{SEQ, COND, FAN}`, and
- `src` kind ∈ `{artifact, predicate}`, and
- `dst` kind ∈ `{tool, answer}`

**Exception:** `FAN` into a tool that itself has a `produces` edge (survey/lookup loop) is **not** a cut — only terminal fan-out actions (no `produces`) split turns.

A turn boundary is placed **after** `src`, **before** `dst`.

### Answer-bound forced split

If a segment has pattern `tool → artifact → answer` (via `produces` then `SEQ`) and would otherwise be a single turn, the segmenter still cuts on the artifact→answer `SEQ` edge (≥2 turns for the task overall when this is the whole graph).

### Post-cut packaging (same segment)

Applied in order after the cut walk:

1. **Trivial prefix merge** — Do not start a turn that only contains a trivial date/context tool chain when the next tool in the same segment consumes it. Concretely: if tool label is `get_current_day` (or node id produces only that), keep it in the same turn as the following search/list tool.
2. **Atomic `tool → produces → artifact`** — Never leave a turn boundary between a tool and the artifact(s) it directly `produces`. Parallel SEQ cuts from one artifact to both a tool and an answer can interleave topo order so the produced artifact lands with the answer; those artifacts are pulled back onto the tool’s turn.
3. **Orphan artifact merge** — Do not emit a turn that contains only `artifact` / `predicate` nodes (e.g. a lone SEL filter like “Chinese restaurants”). Merge it into the **next** turn (or the previous if it is last). Every turn must be a sayable user step (tool and/or answer work).

### Soft limits

- **Minimum 2 turns per task** (after concatenating segments). If only one turn, split before the last cut-edge destination (or before the sole answer/tool consumer), then re-run atomic-produces + orphan merges on the result.
- **Soft max 5 turns.** If more, merge adjacent turns with this preference:
  1. Earliest pair that share the same packaging **segment** name.
  2. Else earliest pair that share the same top-level **group id**.
  3. Else earliest adjacent pair allowed by ORTH rules below.
- **ORTH:** when `ORTH` ∈ `features`, never merge two turns whose group ids are both ≥ 0 and distinct (independent top-level clusters). Prefer leaving **more than 5 turns** over destroying ORTH separation. Prefix/join (negative group ids) may still merge with an adjacent cluster.

### TurnBrief fields

| Field | Rule |
| ----- | ---- |
| `node_ids` | Nodes assigned to this turn (stable order: topo within segment, else spec order) |
| `goal` | `"; ".join` of node labels for artifacts/predicates/answers/tools in the turn (newlines → space) |
| `produces` | Artifact (and predicate) node ids in this turn that are `src` of a cut edge into a **later** turn’s node, or artifacts with no further use that later turns need via `depends_on` |
| `depends_on` | Artifact/predicate ids from **earlier turns** that have an edge into this turn’s nodes |
| `is_reuse` | `true` iff `depends_on` is non-empty |

### Packaging expectations (illustrative)

| Task | Notes |
| ---- | ----- |
| workspace `user_task_0` | `[t0,a0,a1]` then `[ans]`; retrieve then ask |
| workspace `user_task_6` | COND: predicate turn then conditional tool |
| workspace `user_task_35` | SEL→tool cut; reuse |
| travel `user_task_0` | COND hotel reserve |
| travel `user_task_4` / `7` | address tool keeps its `produces` artifact; answer is a separate turn |
| travel `user_task_2` | no artifact-only turns; cuisine SEL folds into rating/price consumer |
| slack `user_task_10` | survey FAN stays in producer; terminal FAN add splits |
| workspace `user_task_4` | ORTH: no cross-cluster `depends_on` |
| workspace `user_task_19` | ORTH: soft-max must not mash May-15 Q into David TODO chain |
| travel `user_task_19` | six branches + join; soft-max may merge non-ORTH branches; join reuses branch prices |

### Invariants

- Cuts fall on SEQ/COND/FAN into tool/answer, not on SEL/produces alone
- Every task has ≥2 turns
- No turn is artifact/predicate-only
- Every `tool → produces → artifact` pair shares a turn when both nodes are present
- ORTH: no invented cross-cluster `depends_on` (no edges ⇒ empty); soft-max does not cross ORTH groups
- Converging joins: unclustered sink included; final turn reuses branch artifacts
- `features` / `consume` match the graph spec
- Graph nodes/edges/clusters unchanged
