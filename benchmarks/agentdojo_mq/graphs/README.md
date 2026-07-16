# AgentDojo-MT Artifact Dependency Graphs

Per-task Graphviz models of **what produces which artifact** and **what later step consumes it**. Taxonomy labels in [`AgentDojoMT Taxonomy.md`](../../agentdojo/benchmark_info/AgentDojoMT%20Taxonomy.md) are the vocabulary; these graphs are the per-task models.

## Layout

```
graphs/
  README.md
  emit.py                 # specs → .gv (+ optional PNG via graphviz)
  specs/                  # machine-readable graph definitions
    workspace.py
    slack.py
    travel.py
    banking.py
  workspace/user_task_N.gv
  slack/user_task_N.gv
  travel/user_task_N.gv
  banking/user_task_N.gv
```

## Node kinds

| Kind | Shape | Meaning |
| ---- | ----- | ------- |
| `tool` | box | AgentDojo tool call (collapsed loops allowed) |
| `artifact` | ellipse | Intermediate information produced / selected |
| `join` | hexagon | COMP merge — ≥2 incomparable artifacts required together |
| `predicate` | diamond | Boolean gate (`COND`) |
| `answer` | note | User-facing deliverable (`consume=answer`) |

## Edge labels

| Label | Meaning |
| ----- | ------- |
| `produces` | Tool → artifact |
| `SEQ` | Sequential dependency (optional `\n(diff)` for compute-on-edge) |
| `SEL` | Selection from a set |
| `COND` | Predicate gates downstream tool |
| `FAN` | One artifact drives multiple sibling actions (collapsed loops or expanded tools) |

**COMP (composition)** is modeled with a `join` node: each source artifact connects via its own `SEQ`/`SEL` edge into the join, then `SEQ` out to the consumer. Do not use a `COMP` edge label.

## Regenerate `.gv` files

```bash
uv run python -m benchmarks.agentdojo_mq.graphs.emit
# optional PNGs if system `dot` is on PATH:
uv run python -m benchmarks.agentdojo_mq.graphs.emit --png
```
