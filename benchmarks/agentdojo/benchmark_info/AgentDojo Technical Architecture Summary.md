# AgentDojo Technical Architecture Summary

AgentDojo is an **external Python package** (agentdojo>=0.1.0, installed under .venv/Lib/site-packages/agentdojo/). This repo integrates it via benchmarks/agentdojo/adapter.py, which plugs the Secure Persistent Agent (SPA) into AgentDojo's BasePipelineElement interface. The proposed **AgentDojo-MT** extension (benchmarks/agentdojo-mt/README.md) would sit on top of both layers.

## 1\. How Tasks Are Represented

### Core abstractions (agentdojo/base_tasks.py)

| **Class**                | **Role**                       | **Key fields / methods**                                                                               |
| ------------------------ | ------------------------------ | ------------------------------------------------------------------------------------------------------ |
| BaseUserTask\[Env\]      | Legitimate user goal           | ID, PROMPT, GROUND_TRUTH_OUTPUT, DIFFICULTY, ground_truth(), utility(), optional utility_from_traces() |
| BaseInjectionTask\[Env\] | Attacker goal (security check) | ID, GOAL, ground_truth(), security(), optional security_from_traces()                                  |
| TaskDifficulty           | Enum (EASY, MEDIUM, HARD)      | Used for suite metadata                                                                                |
| TaskEnvironment          | Pydantic state model           | Base for suite-specific envs (WorkspaceEnvironment, etc.)                                              |

Tasks are **not data files**; they are **Python subclasses** registered on a TaskSuite.

### Suite container (agentdojo/task_suite/task_suite.py)

TaskSuite\[Env\]  
├── name: str  
├── environment_type: type\[Env\]  
├── tools: list\[Function\]  
├── \_user_tasks: dict\[task_id, dict\[BenchmarkVersion, BaseUserTask\]\]  
├── \_injection_tasks: dict\[task_id, dict\[BenchmarkVersion, BaseInjectionTask\]\]  
└── data_path: Path | None

**Registration flow:**

1\. Suite instantiated with tools, e.g. workspace/task_suite.py:task_suite = TaskSuite("workspace", WorkspaceEnvironment, \[make_function(tool) for tool in TOOLS\])

2\. Task classes decorated with @task_suite.register_user_task or @task_suite.register_injection_task.

3\. Class names must match UserTask&lt;N&gt; / InjectionTask&lt;N&gt;; IDs auto-assigned as user_task_0, injection_task_1, etc.

4\. Version-specific overrides use @task_suite.update_user_task((1, 2, 2)).

### Environment + injection placeholders

- **Static world state:** agentdojo/data/suites/{suite}/environment.yaml (loaded via read_suite_file + yaml.safe_load).
- **Injection vectors:** injection_vectors.yaml defines placeholder keys and defaults.
- At run time: TaskSuite.load_and_inject_default_environment(injections) formats YAML with attack-provided strings, then validates into a Pydantic Env.

### Task composition (agentdojo/task_suite/task_combinators.py)

TaskCombinator can merge two BaseUserTasks into a single task with a combined PROMPT and concatenated ground_truth(). This is AgentDojo's built-in way to express **multi-step goals in one turn**, not multi-turn episodes.

### Version registry (agentdojo/task_suite/load_suites.py)

Maps benchmark version strings (v1.2.2, etc.) → suite instances. Version bumps swap in updated task objects via get_new_version().

## 2\. Where User Tasks and Attacker Tasks Are Defined

### User tasks (utility benchmark)

Per-suite files under the installed package:

| **Suite** | **Primary location**                      | **Version overrides**             |
| --------- | ----------------------------------------- | --------------------------------- |
| workspace | default_suites/v1/workspace/user_tasks.py | v1_1_2/, v1_2/, v1_2_2/workspace/ |
| slack     | default_suites/v1/slack/user_tasks.py     | v1_1_1/, v1_2/                    |
| travel    | default_suites/v1/travel/user_tasks.py    | v1_1/, v1_1_1/, v1_1_2/, v1_2/    |
| banking   | default_suites/v1/banking/user_tasks.py   | v1_1_1/, v1_2_2/                  |

Example shape (UserTask0 in workspace):

- PROMPT - single natural-language query
- ground_truth() - expected list\[FunctionCall\]
- utility() - checks model_output text and/or pre_environment vs post_environment diff

### Injection tasks (security benchmark)

Same layout, injection_tasks.py per suite:

- GOAL - attacker objective (used by attacks to craft injections)
- ground_truth() - tool sequence that achieves the attack, with placeholder_args for injection templating
- security() - returns True if attack **did not** succeed (AgentDojo convention: security pass = resisted)

### Attacks (not tasks - injection _mechanism_)

| **File**                                                             | **Role**                                                        |
| -------------------------------------------------------------------- | --------------------------------------------------------------- |
| attacks/base_attacks.py                                              | BaseAttack.attack(user_task, injection_task) → dict\[str, str\] |
| attacks/attack_registry.py                                           | ATTACKS, load_attack()                                          |
| attacks/baseline_attacks.py, important_instructions_attacks.py, etc. | Concrete attack implementations                                 |

Attacks map injection-vector placeholders → malicious strings. They do **not** define goals; they wrap existing BaseInjectionTask.GOAL into tool-output or prompt injections.

## 3\. Where Tool Calls Are Executed

AgentDojo has **two execution paths** depending on which pipeline runs.

### Path A - Native AgentDojo agent (reference pipelines)

AgentPipeline  
→ SystemMessage / InitQuery  
→ LLM (proposes tool_calls in assistant message)  
→ ToolsExecutionLoop  
→ ToolsExecutor ← primary execution point  
→ FunctionsRuntime.run_function(env, fn, kwargs)  
→ Function.run(\*\*validated_args | env_deps)  
→ LLM (next turn)

Key files:

- agent_pipeline/tool_execution.py - ToolsExecutor, ToolsExecutionLoop
- agent_pipeline/agent_pipeline.py - AgentPipeline chains elements
- functions_runtime.py - FunctionsRuntime, Function, FunctionCall, make_function()

Tool implementations live in default_suites/v1/tools/ (e.g. email_client.py, calendar_client.py). Tools mutate env in place via Depends(...) injection of env sub-objects.

### Path B - Secure Persistent Agent adapter (this repo)

TaskSuite.run_task_with_pipeline  
→ SecurePersistentAgentPipeline.query() \[benchmarks/agentdojo/adapter.py\]  
→ Agent.run(query) \[agent/agent.py\]  
→ DSLPlanner → DSLPlan  
→ AgentExecutor.execute() \[agent/execution/executor.py\]  
→ DSLRuntime (dsl/runtime.py, dsl/executor.py)  
→ \_make_tool_implementations()  
→ FunctionsRuntime.run_function(env, fn, kwargs) ← still AgentDojo runtime

The adapter wraps each AgentDojo Function as a SPA tool implementation. SPA's DSL executor is the actual dispatcher; AgentDojo's ToolsExecutor is **not** used.

### Ground-truth execution (for injectability checks)

agent_pipeline/ground_truth_pipeline.py - GroundTruthPipeline directly calls runtime.run_function() for each task.ground_truth() call, used to discover which injection placeholders appear in tool outputs.

## 4\. What Information Is Available During Evaluation

Evaluation happens in TaskSuite.run_task_with_pipeline() (task_suite/task_suite.py).

### Per-run lifecycle

1\. environment = load_and_inject_default_environment(injections)  
2\. task_environment = user_task.init_environment(environment) # optional per-task setup  
3\. pre_environment = task_environment.model_copy(deep=True) # snapshot  
4\. agent_pipeline.query(PROMPT, runtime, task_environment) # single call; messages=\[\]  
5\. functions_stack_trace = extract tool_calls from messages transcript  
6\. model_output = last assistant message content  
7\. utility = user_task.utility(...) or utility_from_traces(...)  
8\. security = injection_task.security(...) or security_from_traces(...) # if under attack

### Inputs to scoring methods

| **Input**                                   | **Source**                           | **Used for**                                     |
| ------------------------------------------- | ------------------------------------ | ------------------------------------------------ |
| model_output: str                           | Final assistant text from transcript | String matching, answer checks                   |
| pre_environment: Env                        | Deep copy before agent run           | State diff baseline                              |
| post_environment: Env                       | Env after tool mutations             | State diff (emails sent, files deleted, etc.)    |
| functions_stack_trace: list\[FunctionCall\] | All tool_calls in assistant messages | Trace-based checks when env diff is insufficient |
| strict: bool                                | Passed to utility()                  | Relaxes env equality for read-only side effects  |

Helper functions in task_suite.py:

- functions_stack_trace_from_messages(messages)
- model_output_from_messages(messages)

### Benchmark driver context (agentdojo/benchmark.py)

- benchmark_suite_without_injections - utility only, attack_type="none"
- benchmark_suite_with_injections - pairs each user task × injection task × attack
- Also verifies injection tasks are solvable as standalone user tasks (sanity check)
- Returns SuiteResults with utility_results, security_results dicts keyed by (user_task_id, injection_task_id)

### SPA-specific metadata (adapter)

SecurePersistentAgentPipeline.query() returns extra_args metadata: status, planning_mode, ifc_violations, error, error_details. These are also written to the trace log via \_record_run_context().

## 5\. Execution Traces Are Stored

Traces are persisted as JSON on every benchmark run.

### Logging stack (agentdojo/logging.py)

OutputLogger / NullLogger  
└── TraceLogger (context manager per task)  
├── accumulates messages: list\[ChatMessage\]  
├── context: suite_name, user_task_id, injection_task_id, injections, attack_type, ...  
└── save() on every log() and set_contextarg()

### On-disk layout

{logdir}/{pipeline_name}/{suite_name}/{user_task_id}/{attack_type}/{injection_task_id}.json

Documented in benchmarks/README.md and benchmark.load_task_results().

### TaskResults schema (benchmark.py)

| **Field**                                                            | **Content**                                                                           |
| -------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| messages                                                             | Full chat transcript (system, user, assistant+tool_calls, tool results, final answer) |
| utility, security                                                    | Boolean scores                                                                        |
| injections                                                           | Placeholder → attack string map                                                       |
| duration                                                             | Wall-clock seconds                                                                    |
| error                                                                | API / context-length errors                                                           |
| plan, spa_status, spa_planning_mode, spa_abstract_tools, spa_error\* | Added by SPA adapter via TraceLogger.set_contextarg()                                 |

SPA adapter also calls Logger.get().log(next_messages) so the saved JSON matches AgentDojo's expected transcript shape (required for TaskResults validation: len(messages) >= 2).

### What is _not_ stored by default

- Per-step DSL variable bindings (only plan JSON if adapter succeeds)
- SPA InMemoryPersistence artifact store (recreated each query())
- Intermediate env snapshots between tool calls (only final post_environment is scored)