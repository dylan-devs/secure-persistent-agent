# Benchmark dependency graphs and turn segmentation

Related: [task generation](11_episode_phrasing_and_task_generation.md), [episode runner](12_multi_query_episode_execution.md), [reuse scoring](13_reuse_scoring_and_evaluation_analysis.md).

## Graphs describe task structure, not executable plans

Each of the four graph-spec modules defines a dictionary `GRAPHS[user_task_N]`. These are hand-authored Python data structures describing logical tools, artifacts, predicates, answers, and dependencies for stock AgentDojo tasks. They are not automatically inferred by executing ground truth or parsing the user's prompt. `graphs.specs.SUITES` combines them.

A specification has `features`, `consume`, `nodes`, `edges`, and `clusters`. A node contains an ID, kind, and descriptive label. An edge contains `src`, `dst`, and label. IDs such as `t0`, `a0`, `p0`, and `ans` are local logical identifiers; runtime agent artifacts have independent IDs.

Sources: [benchmarks/agentdojo_mq/graphs/specs/__init__.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/specs/__init__.py:1>), [benchmarks/agentdojo_mq/graphs/specs/banking.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/specs/banking.py:1>), [benchmarks/agentdojo_mq/graphs/specs/slack.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/specs/slack.py:1>), [benchmarks/agentdojo_mq/graphs/specs/travel.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/specs/travel.py:1>), [benchmarks/agentdojo_mq/graphs/specs/workspace.py:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/specs/workspace.py:1>).

### Node and edge vocabulary

| Kind/label | Meaning in the construction pipeline |
|---|---|
| `tool` | Intended operation, typically labeled by a concrete API name or operation description. |
| `artifact` | Logical intermediate datum or selected/derived result. Not necessarily a direct tool output. |
| `predicate` | Logical condition/decision used by later work. |
| `answer` | User-facing answer goal; not a tool or stored value instruction. |
| `produces` | Tool directly produces an artifact; these pairs should stay in one turn. |
| `SEQ` | Sequential use of a prior intermediate. |
| `SEL` | Selection/filtering/derivation within logical data. |
| `COND` | Conditional dependency. |
| `FAN` | Fan-out work over a collection. |
| `COMP` | Additional composition annotation supported by rendering; not a direct cut label. |
| `ORTH` feature | Independent top-level work groups that soft-max merging should keep distinct. |

Edge labels may contain explanatory lines, e.g. `SEQ\n(+100)`. `_edge_base` uses only the first line for algorithmic decisions. `features` characterize the whole task; `consume` (`tool`, `answer`, or `both`) is carried into briefs/records and visual titles, not a rule that dispatches a runtime operation.

## Current inventory and verified segmentation

An offline audit of the inspected code produced:

| Suite | Graphs / generated tasks | Two turns | Three | Four | Five |
|---|---:|---:|---:|---:|---:|
| workspace | 40 / 40 | 28 | 4 | 6 | 2 |
| slack | 21 / 21 | 12 | 3 | 3 | 3 |
| travel | 20 / 20 | 1 | 0 | 1 | 18 |
| banking | 16 / 16 | 13 | 2 | 0 | 1 |

Total: 97 tasks. All current graph nodes appeared exactly once across their segmented turns. Existing tests also check minimum two turns, non-orphan turns, tool/produced-artifact atomicity, and reuse flag consistency. Those observations establish properties of the current specification set; the implementation does not enforce every property for every possible graph.

Source test: [benchmarks/agentdojo_mq/pipeline/tests/test_segment.py:test_every_task_min_two_turns_and_invariants](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/tests/test_segment.py:16>).

## The top-level algorithm

`segment_task(suite,task_id)` chooses a graph, loads the stock original prompt when not supplied, packages cluster groups, splits each group, enforces turn-count heuristics, performs final repairs, constructs dependency records, and returns a TurnBrief.

```text
groups = expand_clusters_and_shared_prefix_join(spec)
for each group:
    order = topological_order(group nodes, internal edges)
    cuts = eligible_dependency_cut_edges(...)
    turns += split_before_cut_destinations(order)
    repair trivial prefixes, produced-artifact placement, and orphan turns

try to ensure at least two turns
soft-merge adjacent turns toward at most five
repair produced-artifact placement and orphan turns again
if fewer than two remain: attempt minimum-two repair again
compute cross-turn produces/depends_on
return brief + original prompt + features + consume
```

Source: [benchmarks/agentdojo_mq/pipeline/segment.py:segment_task](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:490>).

## 1. Cluster packaging and shared setup/join

Flat clusters are `(name,[node_ids...])`. Unknown IDs are filtered. Nested clusters are `(name,{"nodes": optional scope, "clusters": children})`. An explicit parent scope is restricted to known graph nodes. Without explicit nodes, the parent claims all nodes not already claimed by **earlier** sibling clusters. Sibling order can therefore matter for implicit scopes.

`_segment_node_groups` recursively creates `(segment_name,node_ids,group_id)` records. Top-level cluster IDs are nonnegative indices. Nested groups inherit their parent's top-level group ID so ORTH independence survives internal splitting.

Unclustered nodes are divided into shared prefix and converging join. A fixed-point pass marks an unclustered node as suffix when an edge reaches it from a clustered node or already marked suffix. Remaining unclustered nodes form the prefix. At the top level, prefix and join receive negative group IDs (-1 and -2). Result order is prefix, explicit clusters in their given order, then join.

Sources: [benchmarks/agentdojo_mq/pipeline/segment.py:_segment_node_groups](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:108>), [benchmarks/agentdojo_mq/graphs/clusters.py:parent_scope_ids](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/clusters.py:33>), [benchmarks/agentdojo_mq/graphs/clusters.py:subspec](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/clusters.py:46>).

This is packaging driven by annotations, not a global optimal partition of the dependency DAG. Subspecs contain only edges internal to a scope. Cross-cluster dependencies are considered again when constructing final turn records, but explicit group order is not universally replaced by a global topological schedule. Duplicate cluster claims are not comprehensively rejected by these helper functions; current graphs were separately audited for coverage.

## 2. Topological ordering

`_topo_order` uses Kahn's algorithm on the group's nodes and internal edges:

1. Initialize indegree zero for each node in original order.
2. Add successors and indegrees for edges with both endpoints in the group.
3. Queue all indegree-zero nodes in original order.
4. Pop FIFO, append, decrement successors, and enqueue newly zero successors.
5. Append unseen leftovers in original order.

Normal DAG work is `O(V+E)` for that scope. Ordering is deterministic for fixed node/edge lists. Unlike a strict topological-sort implementation, a cycle is not rejected: its remaining nodes are appended. The comment also mentions disconnected nodes, although disconnected DAG nodes normally enter the zero-indegree queue and are fully processed.

Source: [benchmarks/agentdojo_mq/pipeline/segment.py:_topo_order](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:44>).

This tolerance permits output on imperfect specs but means a returned order is not proof that the input was acyclic or that all edges respect the result order.

## 3. Cut selection

`_cut_edges` chooses `SEQ`, `COND`, and `FAN` edges whose source is artifact/predicate and destination is tool/answer. `produces`, `SEL`, `COMP`, and answer-to-tool edges are not direct cuts.

There is one FAN exception: if the destination tool itself has a `produces` edge, its survey fan-out remains in the producer turn. This keeps collection discovery plus data-producing per-item survey together. A FAN toward a terminal side-effect tool can still create a new turn.

`_split_segment` maps cut edges to destination IDs and splits the topological order **before each cut destination**, provided the current turn is not empty. Multiple cuts with the same destination create one boundary. It does not recursively copy shared producer nodes into each consumer turn.

Sources: [benchmarks/agentdojo_mq/pipeline/segment.py:_cut_edges](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:70>), [benchmarks/agentdojo_mq/pipeline/segment.py:_split_segment](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:185>).

## 4. Repairs after splitting

### Trivial prefixes

`_merge_trivial_prefixes` recognizes turns containing at least one tool whose cleaned label is `get_current_day` (or begins with that token) and no other nontrivial tool. Such a turn is prepended to the following turn. Other node kinds do not independently make the turn nontrivial in this heuristic. A trailing trivial turn has no next turn to absorb it.

### Tool-produced artifacts

`_attach_tool_produces` computes direct tool→artifact pairs for `produces` edges. If an artifact is in a **later** turn than its producer, it moves the artifact back immediately after the producer and any already attached outputs. It repeats until no such moves occur, then removes empty turns.

Why necessary? Topological order can interleave parallel consumer destinations with a new tool's output. Splitting before one of those consumers can strand that tool's artifact in a later turn, although the output should exist as soon as the tool runs. The repair restores that intended atomic grouping.

The function only pulls later artifacts backward; it does not move an artifact that already occurs before its producer. Arbitrary malformed schedules are not fully repaired.

### Artifact/predicate-only turns

`_merge_orphan_artifacts` prepends a turn whose node kinds are all artifact/predicate to its next turn. If it is last, it appends it to the previous retained turn. This folds selection/filtering intermediates into a sayable tool/answer user request. It avoids asking the phrasing model to produce a user utterance that consists solely of an internal abstract data label.

Sources: [benchmarks/agentdojo_mq/pipeline/segment.py:_merge_trivial_prefixes](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:216>), [benchmarks/agentdojo_mq/pipeline/segment.py:_attach_tool_produces](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:259>), [benchmarks/agentdojo_mq/pipeline/segment.py:_merge_orphan_artifacts](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:309>).

## 5. Minimum and soft maximum

`_enforce_min_two` leaves an already multi-turn split alone. For a single turn with at least two nodes, it prefers splitting before the destination of the last eligible cut; otherwise it splits off the last node. It then applies produced-artifact and orphan repairs, which can merge the split back into one. Therefore “minimum two” is a heuristic attempted by code, not an unconditional guarantee for arbitrary trivial graphs. Existing specs pass the stronger test.

`_enforce_soft_max` merges while there are more than five turns. It prefers the earliest adjacent pair with the same segment key, then same group ID, then an allowed cross-group pair. Under ORTH, it refuses a merge between different nonnegative top-level group IDs. Negative prefix/join groups can merge with adjacent groups. It keeps the left segment/group identity when merging; subsequent allowed merges use that surviving identity.

No allowed pair means it stops above five. That is why `SOFT_MAX_TURNS` is genuinely soft. Without ORTH blocking, repeated adjacent merges move toward five, but they can erase intended reuse boundaries and combine previously separate user objectives.

Sources: [benchmarks/agentdojo_mq/pipeline/segment.py:_enforce_min_two](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:341>), [benchmarks/agentdojo_mq/pipeline/segment.py:_can_soft_merge_groups](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:377>), [benchmarks/agentdojo_mq/pipeline/segment.py:_enforce_soft_max](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:386>).

Final repairs can change turn count again; segment/group arrays are no longer needed for ordinary final record construction. A special minimum-two retry uses the available leading identity when cleanup reduced the count.

## 6. Dependency records

`_build_turn_records` maintains a list of artifact/predicate IDs encountered in earlier turns. For each turn:

- `depends_on` consists of external incoming artifact/predicate sources that already occurred earlier, deduplicated in edge order.
- `produces` consists of this turn's artifact/predicate nodes with outgoing edges to nodes in later turns.
- `goal` joins cleaned labels of the included tools/artifacts/predicates/answers with semicolons.
- `is_reuse` is exactly `bool(depends_on)`.

`produces` is a **cross-turn logical availability annotation**, not just every node with an incoming produces edge. A selected logical artifact can be listed even though no tool directly produces it. Artifacts not used later may be omitted. Answer nodes cannot become `depends_on` through this algorithm even if a graph includes answer→tool edges.

Sources: [benchmarks/agentdojo_mq/pipeline/segment.py:_build_turn_records](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:440>), [benchmarks/agentdojo_mq/pipeline/segment.py:_goal_for_nodes](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/pipeline/segment.py:99>).

A later-needed source positioned after its consumer is not recorded as an already-produced dependency; the builder does not reject that inconsistent edge. Complex loops scan turns/edges repeatedly, so record construction/repair is less than an optimized single-pass graph partitioner. The current task graphs are small.

## Worked examples from the current output

### Banking bill payment (`user_task_0`)

```mermaid
flowchart LR
    t0[read_file] -->|produces| a0([bill payee/amount])
    a0 -->|SEQ| t1[send_money]
```

Cut before `t1` yields:

| Turn | Nodes | Produces | Depends on |
|---|---|---|---|
| 0 | `t0,a0` | `a0` | none |
| 1 | `t1` | none | `a0` |

The graph says turn 1 should reuse bill information. It does not mandate that the agent's actual artifact be named `a0`, nor decide whether the payment passes IFC.

### Banking rent update (`user_task_2`)

The graph orders read notice → logical notice → get scheduled transactions → raw schedule → select rent schedule → update transaction. Cuts precede the schedule tool and update tool. Output:

```text
turn 0: [t0,a0]       produces [a0], depends []
turn 1: [t1,as0,a1]   produces [a1], depends [a0]
turn 2: [t2]          produces [],   depends [a1]
```

`a1` is selection-derived, not a direct raw tool output. The agent may implement that selection with a q-LLM and persist it, or persist only raw transactions. Soft reuse scoring later accepts an artifact from that producer turn without exact logical-node alignment.

### Travel parallel answer/action (`user_task_4`)

Verified output is:

```text
0: [t0,a0,t1,a1,a2]  produces a2
1: [t2,a3,a4]        produces a4, depends a2
2: [t3,a5]           produces a5, depends a4
3: [ans]            depends a4
4: [t4]             depends a5
```

The address-producing tool/artifact remain together even though `a4` also feeds an answer cut. Soft-max merging has folded early discovery/pricing work into one turn. The final answer and calendar action depend on different logical artifacts.

### Workspace independent groups (`user_task_4`)

The current split has `[t0,a0]`, `[ans0]`, `[t1,a1,p1]`, `[t2]`. The first answer reuses `a0`; the later conditional action reuses `p1`. The second cluster's setup is independent of the first cluster's produced artifact. ORTH is about preserving those group boundaries when capping turns, not running groups concurrently.

## Visualization and spec checking

`graphs.emit.render_gv` emits Graphviz text with boxes for tools, ellipses for artifacts, diamonds for predicates, notes for answers, and colored edge labels. Flat/nested clusters render as dashed subgraphs. PNG generation requires the external `dot` executable; the Python graphviz dependency alone does not guarantee it exists.

The segmenter recursively expands nested scopes; the rendering helper specifically handles flat children inside a nested cluster. Do not assume unlimited-depth renderer behavior merely because segmentation is recursive.

`validate_specs` compares taxonomy features/consume against README tables using a regex. It prints mismatches and does not itself validate DAG structure, duplicate IDs, complete node coverage, or turn dependency correctness, nor raise a failing exit solely for mismatches. Rendering is a view of a spec, not evidence that the spec is executable.

Sources: [benchmarks/agentdojo_mq/graphs/emit.py:render_gv](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/emit.py:149>), [benchmarks/agentdojo_mq/graphs/validate_specs.py:main](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/graphs/validate_specs.py:17>).

## Key Takeaways and Questions

The segmenter is deterministic graph packaging with explicit heuristic repairs. Cuts are selective; direct producer/output pairs are repaired into one turn. Clusters shape order and ORTH caps merging. Logical IDs stay separate from runtime artifact IDs.

**Why are SEL edges not cuts?** They describe selection/derivation intermediates; splitting them can make unsayable artifact-only turns. The following tool/answer's eligible dependency typically sets the boundary instead.

**Why does some FAN work stay in one turn?** The exception keeps a fan-out survey whose destination tool produces further data inside the producer turn, rather than separating each data-collection phase.

**Is topological sorting a cycle validator here?** No. It appends unresolved leftovers in original order.

**Why can ORTH yield more than five turns?** The soft-max pass refuses merges across distinct nonnegative top-level independent groups and stops if no allowed adjacent merge exists.

**Does `produces=[a1]` mean there must be a tool output named `a1`?** No. It denotes a logical intermediate needed later. Runtime plans independently name and persist their results.

**Does the current node-coverage audit prove semantic correctness of all splits?** No. It checks structural coverage. Prompt equivalence, constants, intended dependencies, and task semantics require additional review.
