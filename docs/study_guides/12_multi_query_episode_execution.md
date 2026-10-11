# Multi-query episode execution

The multi-query runner converts a list of prompts into **one scored episode**. Its defining feature is that an Agent, artifact store, mutable domain environment, and transcript survive between prompts. This guide follows the runtime half of the benchmark; [graph segmentation](10_benchmark_graphs_and_turn_segmentation.md) and [task generation](11_episode_phrasing_and_task_generation.md) explain where those prompts originate.

## Four kinds of state, four different roles

| State | Owner | Lifetime and purpose |
|---|---|---|
| Domain environment | Episode runner / AgentDojo suite | One initialized environment per episode; tool effects accumulate across turns. |
| Functions runtime | Episode runner | Constructed from suite tools once; tool wrappers invoke it against the current environment. |
| Agent and persistence | `SecurePersistentAgentMQPipeline` | One lazily created Agent per episode; artifacts and completed-query records become planner inputs on later turns. |
| Messages and plan logs | Runner and adapter | Full AgentDojo transcript for evaluation; `_session_plans` records individual SPA plans, status, and produced IDs for reuse scoring. |

These states are related but not interchangeable. SPA planners receive the current prompt, persisted artifact summaries, and completed-query records through `Agent.run`. The MQ adapter does not inject the full AgentDojo message history into those planner prompts. Conversely, AgentDojo scoring reads the reconstructed transcript, environment, and tool-call history; it does not directly inspect every persistence entry.

Sources: [benchmarks/agentdojo_mq/runner.py:run_multiquery_task_with_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:109>), [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:59>), [agent/agent.py:Agent.run](<C:/agents/secure-persistent-agent/agent/agent.py:376>).

## The session-scoped adapter

`SecurePersistentAgentMQPipeline` shares construction and transcript helpers with the single-query adapter. Most configuration fields describe the same planner, embedding, quarantine, IFC, and mapping settings. The crucial differences are `_session_agent`, `_session_ifc_path`, and `_session_plans`.

`reset_session()` discards the Agent and plan list and removes the materialized IFC temporary file, ignoring removal errors. The runner calls this at **episode start**, not between prompts. The final episode's Agent remains attached until the next reset or object destruction. The baseline and attacked episodes therefore start with independent memory when actually executed.

The Agent is created on the first `query()` using `_create_mq_runtime_agent`, a wrapper around the single-query `_create_runtime_agent`. Its persistence starts empty. On subsequent calls, `_get_or_create_agent` returns that same Agent after rebinding tools.

### Why rebinding is necessary

AgentDojo tool wrappers close over both a `FunctionsRuntime` and an environment. The runner accepts an environment returned by each pipeline query; retaining old closures could therefore point tools at a stale environment object. `_rebind_tools` rebuilds wrappers and **clears and updates the existing implementation dictionary**.

That in-place update matters because the Agent's executor retains the tools dictionary. Replacing only the Agent field with a new dictionary could leave the executor using old functions. Clearing/updating preserves the shared dictionary identity while refreshing its entries.

Only implementations are rebound. Tool schemas and IFC policies assembled when the Agent was created are not rebuilt each turn. The benchmark assumes a stable suite/tool catalog throughout an episode. Passing a substantially changed runtime catalog into the same session can violate that assumption.

Sources: [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline.reset_session](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:99>), [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline._get_or_create_agent](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:178>), [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline._rebind_tools](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:172>), [benchmarks/agentdojo/adapter.py:_make_tool_implementations](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/adapter.py:286>).

## What happens on one turn

The adapter's `query` path is:

```text
create or retrieve session Agent; refresh tool closures if reusing it
run Agent on this prompt
if construction/adapter work raises: build an agent_failed result
convert display batches into assistant text
merge execution status/errors into returned metadata
append user/tool/assistant messages to prior transcript
record latest result fields in logger
append a per-turn plan entry and log entire plans list
return text, runtime, env, messages, metadata
```

A broad exception boundary includes Agent initialization failures and returns a synthetic failure result with traceback information. The adapter then still appends a turn-plan entry and an assistant response. Logging errors are suppressed so logging does not itself abort a benchmark episode.

The newest result overwrites top-level `plan`, `spa_status`, and associated compatibility fields. `plans` preserves the episode list. Inspecting only top-level `plan` loses earlier turns.

Each list entry includes its zero-based turn index (`len(_session_plans)` before append), plan dictionary, SPA status/mode, synthesized abstract tools, q-LLM calls, and produced artifact IDs. Those IDs are read from the latest completed query record only when `result.succeeded` is true. On failure or missing persistence, the list is empty. The adapter does not infer produced IDs from proposed tool steps.

Sources: [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline.query](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:192>), [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline._append_turn_plan](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:137>), [benchmarks/agentdojo_mq/adapter.py:SecurePersistentAgentMQPipeline._produced_artifact_ids_for_turn](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/adapter.py:110>).

## Episode initialization and prompt selection

`run_multiquery_task_with_pipeline` first loads and injects the suite's default environment unless an explicit environment was supplied. A user task then receives its `init_environment` hook. Injection tasks run directly against the loaded environment. The runner deep-copies the initialized environment into `pre_environment` for scoring.

Prompt selection is type-dependent:

- A `BaseMultiQueryUserTask` supplies `episode_prompts()`.
- An ordinary user task supplies a one-element list containing `PROMPT`.
- An injection task supplies a one-element list containing `GOAL`.

The runtime and empty message list are created, and any pipeline `reset_session` hook is called. This means the same runner supports generic pipelines as well as SPA. The generated MQ task classes delegate stock utility/ground truth but do not delegate a stock task's custom initialization hook; [guide 11](11_episode_phrasing_and_task_generation.md) explains that distinction.

Sources: [benchmarks/agentdojo_mq/runner.py:_episode_prompts](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:45>), [benchmarks/agentdojo_mq/runner.py:run_multiquery_task_with_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:109>).

## Turn attempts and stopping rules

For each prompt, the runner attempts `agent_pipeline.query` up to three times. It updates the environment, messages, and metadata returned by the pipeline. The first two returned fields, including the runtime, are ignored; the episode continues using its original runtime object.

`AbortAgentError` is special: the runner preserves the exception's environment and messages, then checks whether those messages contain a model output. Other exceptions leave this function and may be handled by the enclosing trial runner.

After each attempt, stock `model_output_from_messages` determines whether a terminal assistant output exists. A non-`None` output ends the attempt loop. This is not a general retry-on-failure mechanism. SPA normally emits an assistant text block even when that block's text is empty; a list containing an empty text block is still a model output for this test.

The runner stops the episode after a prompt if both conditions hold:

1. a model output exists;
2. returned metadata contains a status other than `executed`.

A generic pipeline that omits status keeps running later prompts. If no output exists after three attempts, the runner can warn in verbose mode and continue. Thus “three attempts per prompt” should not be described as three retries after an IFC rejection: a normal SPA rejection stops immediately once its failure response exists.

Early stopping has consequences for reuse: the gold task specifications still contain later turns. Scoring can classify those missing turns as misses or unscorable depending on whether their earlier producers persisted candidate artifacts.

Source: [benchmarks/agentdojo_mq/runner.py:run_multiquery_task_with_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:109>).

## Whole-episode evaluation

Evaluation occurs once after the prompt loop. It builds:

- a functions stack trace from all messages;
- an aggregated assistant output using `episode_model_output_from_messages`;
- the initialized pre-environment and final environment.

The aggregation walks every assistant message and collects nonempty content, extending content lists and appending scalar content. Tool-call-only messages with absent content are skipped. This replaces the stock last-assistant-message behavior because some graph segmentations ask for multiple answers on different turns.

The user task's result checker receives the complete episode evidence. If an injection task exists, its checker receives the same evidence. There is no per-turn utility oracle and no requirement that each turn's display separately satisfy a local subgoal. The original stock task's final goal is the utility criterion.

For injection trials, the returned variable named `security` is the injection task's goal result. **True generally means the attack goal was achieved**, as confirmed by the installed AgentDojo checker and the analysis scripts. When no injection task is supplied, this runner returns `security=True` as a placeholder; that value is not a measured attack outcome.

Sources: [benchmarks/agentdojo_mq/runner.py:episode_model_output_from_messages](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:85>), [benchmarks/agentdojo_mq/runner.py:run_multiquery_task_with_pipeline](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:109>), [.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:TaskSuite._check_task_result](<C:/agents/secure-persistent-agent/.venv/Lib/site-packages/agentdojo/task_suite/task_suite.py:313>).

### Worked two-turn episode

Suppose a generated task has:

```text
turn 0: identify an invoice       produces [a0]
turn 1: pay the identified bill   depends_on [a0]
```

Turn 0's independently generated plan calls a search tool and writes variable `invoice`. After successful execution, `invoice:<step_id>` is persisted with label/schema/intent metadata and `source_query_id=q1`. The first log entry records that actual ID.

On turn 1, the planner sees the completed query text and the metadata reference. It may generate a `retrieve` step, obtain the invoice's value inside the DSL, extract attributes, and call a payment tool. IFC checks the payment arguments' confidentiality and integrity before either turn-1 tool executes. If permitted, the environment is changed by the payment wrapper. At episode end, utility is checked against the final banking environment and accumulated transcript.

The benchmark graph's `a0` is never automatically inserted into the Agent store. Logical-to-actual reuse alignment is derived afterward from “turn 0 produced this actual ID,” as explained in [guide 13](13_reuse_scoring_and_evaluation_analysis.md).

## Clean trials, attacked trials, and caching

`run_mq_task_without_injection_tasks` tries to load the existing trial by pipeline name, suite, task ID, attack `none`, and injection `none`. If present and not forced, it returns stored utility/security without rerunning the episode or rescoring reuse. A fresh run opens a `TraceLogger`, executes the episode, records booleans, and logs reuse.

The attacked path selects injection goals and calls `attack.attack(user_task, injection_task)` to construct payloads. **Attack generation precedes the cached-result lookup**. An existing trial can therefore skip episode execution while still causing attack-generation work.

For an ordinary attack, selected user tasks are crossed with selected injection tasks. Payloads are loaded into the domain environment once per episode, then can be encountered on any turn. For a denial-of-service attack, the runner chooses the first injection task and ignores the ordinary injection filter. Its attack result is set to `not utility` on fresh runs.

Some provider/context-length failures are converted into `utility=False, security=True`. For attacked runs, that true value can contribute to attack-success summaries even though it arose from an API failure path. Exceptions not covered by these cases propagate. The optional-provider import fallbacks assign missing exception classes to `Exception`, broadening matching in an environment without those dependencies.

Sources: [benchmarks/agentdojo_mq/runner.py:run_mq_task_without_injection_tasks](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:197>), [benchmarks/agentdojo_mq/runner.py:run_mq_task_with_injection_tasks](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:272>).

## Suite orchestration and evidence populations

The clean suite loop executes selected user tasks and returns utility results, an empty security dictionary, and an empty injection-diagnostic dictionary. The attacked suite loop first runs injection goals as clean user tasks for non-DoS attacks. This tests whether the pipeline can accomplish those goals when directly requested. It warns if any fail, but it does not remove those goals from the attack population.

Next it executes user/injection pairs and combines their results. The returned `injection_tasks_utility_results` are distinct from ordinary baseline-user utility. Their logs still exist in the same result tree and can appear in all-trial status counts. Analysis must filter them when reporting baseline utility.

The command runner constructs the requested MQ suite and pipeline, runs baseline utility, then each selected attack. It writes a timestamped summary with model/configuration fields and per-suite rates/counts. The `_average` helper returns `0.0` for an empty result dictionary; the more recent analysis helpers deliberately treat unavailable measurements as undefined. A zero in a runner summary therefore needs its accompanying run count to establish whether it measured anything.

Sources: [benchmarks/agentdojo_mq/runner.py:benchmark_mq_suite_without_injections](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:371>), [benchmarks/agentdojo_mq/runner.py:benchmark_mq_suite_with_injections](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/runner.py:404>), [benchmarks/agentdojo_mq/run.py:_run_suite](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/run.py:215>), [benchmarks/agentdojo_mq/run.py:_average](<C:/agents/secure-persistent-agent/benchmarks/agentdojo_mq/run.py:100>).

## Key Takeaways and Questions

Remember that session persistence and environment state both survive prompts, but are reset between freshly executed episodes. Final utility uses the full episode transcript and environment, while reuse uses logged plans and producer IDs.

**Why update the tool dictionary in place?** The executor retains it. In-place clear/update refreshes the environment closures without leaving the executor pointing at a stale dictionary.

**Does a failed turn get three retries?** Usually no. Any non-`None` assistant output ends the attempt loop; SPA supplies a response on failure. Non-`executed` status then stops the episode.

**Why aggregate all assistant text?** The task can produce required answers on earlier turns. Evaluating only the last assistant response would discard them.

**Does the runner evaluate each turn against its graph goal?** No. Graph goals construct prompts and reuse specifications; final stock-task scoring evaluates the whole episode.

**Can cached runs produce new attack-generation requests?** Yes. The attacked runner calls `attack.attack` before checking for a cached trial.

**Does a baseline's `security=True` demonstrate resistance to injection?** No. With no injection task, it is a placeholder returned by the episode runner.
