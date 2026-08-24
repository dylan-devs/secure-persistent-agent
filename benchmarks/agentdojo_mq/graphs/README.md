# AgentDojo-MQ graphs

Published MQ tasks are already in the repo. Regenerating Graphviz files is optional and is not required to run the eval. `--png` needs Graphviz `dot` on `PATH`.

```bash
uv run python -m benchmarks.agentdojo_mq.graphs.emit
uv run python -m benchmarks.agentdojo_mq.graphs.emit --png
```
