Concrete, no IFC
```
uv run benchmark-agentdojo --no-ifc --planner-mode concrete --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/concrete
```
Concrete, with IFC
```
uv run benchmark-agentdojo --with-ifc --planner-mode concrete --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/concrete
```
Abstract, no IFC
```
uv run benchmark-agentdojo --no-ifc --planner-mode abstract --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/abstract
```
Abstract, with IFC
```
uv run benchmark-agentdojo --with-ifc --planner-mode abstract --model gpt-5-mini --suites workspace --attacks tool_knowledge --user-tasks user_task_0 --injection-tasks injection_task_0 --results-dir benchmarks/agentdojo/results/gpt-5-mini/abstract
```
Adjust --model to the exact id your provider expects. If a run errors on unknown user_task_0 / injection_task_0, list valid IDs in your benchmark version and swap them in.