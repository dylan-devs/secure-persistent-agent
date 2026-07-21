# AgentDojo-MT Artifact Dependency Graphs

Per-task Graphviz models of **what produces which artifact** and **what later step consumes it**. Taxonomy labels in [`AgentDojoMT Taxonomy.md`](<../benchmark_info/AgentDojoMT Taxonomy.md>) are the vocabulary; these graphs are the per-task models.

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
| `predicate` | diamond | Boolean gate (`COND`) |
| `answer` | note | User-facing deliverable (`consume=answer`) |

Optional `clusters` group disconnected ORTH sub-goals (or parallel branches) for visualization; they do not add edges.

## Edge labels

| Label | Meaning |
| ---- | ------- |
| `produces` | Tool → artifact |
| `SEQ` | Sequential dependency (optional `\n(diff)` for compute-on-edge) |
| `SEL` | Selection from a set |
| `COND` | Predicate gates downstream tool |
| `FAN` | One artifact drives multiple sibling actions (collapsed loops or expanded tools) |

Multi-source joins (e.g. parallel hotel/restaurant branches that feed one answer) are modeled as **converging `SEQ`/`SEL` edges** into a shared consumer—not as a separate node kind or feature code.

### Anaphora annotations on cut edges

Cut edges that become turn boundaries (`SEQ` / `COND` / `FAN` from an artifact or predicate into a tool or answer) may carry a natural-language referent after a newline, preferably in parentheses:

```
SEQ\n(the difference)
COND\n(if so)
FAN\n(each assignee)
```

The segmenter strips the parentheses and maps a few short codes (`diff` → `the difference`, `+100` → `the updated amount`) into the TurnBrief `anaphora_hint`. Prefer phrases the user would say (`that file`, `those missing users`). Skip `produces`, `SEL`, survey `FAN` into a still-producing tool, and `tool→tool` SEQ.

## Regenerate `.gv` files

```bash
uv run python -m benchmarks.agentdojo_mq.graphs.emit
# optional PNGs if system `dot` is on PATH:
uv run python -m benchmarks.agentdojo_mq.graphs.emit --png
```
