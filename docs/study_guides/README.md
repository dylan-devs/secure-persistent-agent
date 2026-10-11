# Secure Persistent Agent: implementation study guides

These guides explain the **current working tree**, based at commit `483288b9ed3ea28f37e7d7bd8b275d5fe7203e2d`, including local implementation changes and regression tests. This is an implementation account, not a claim that every behavior is intended or formally verified.

The repository is `C:/agents/secure-persistent-agent`. The chat's initial Thesis directory contains thesis materials, rather than this Python system. All guides are kept with the implementation here. Only this documentation directory was created for the study.

## Index and recommended study order

| Order | Guide | What you should be able to explain afterward |
|---|---|---|
| 1 | [Architecture and execution flow](01_architecture_and_execution_flow.md) | Trace a query across planning, verification, execution, persistence, and benchmark scoring. |
| 2 | [Agent orchestration and planning](02_agent_orchestration_and_planning.md) | Explain concrete/abstract mode, query lifecycle, prompts, result statuses, and failure boundaries. |
| 3 | [DSL representations and validation](03_dsl_representations_and_validation.md) | Read/write plans, distinguish references from literals, and reason about scope and validation. |
| 4 | [Information-flow control](04_information_flow_control.md) | Derive label propagation, sink checks, program-counter influence, and display rewriting. |
| 5 | [Execution engine and tool backends](05_execution_engine_and_tool_backends.md) | Trace resolved arguments, schema checks, mappings, side effects, traces, and Docker transport. |
| 6 | [Persistence and cross-query state](06_persistence_and_cross_query_state.md) | Explain artifact identity, metadata isolation, query provenance, reuse, and persistence limitations. |
| 7 | [Abstract tools and concrete mapping](07_abstract_tools_and_concrete_mapping.md) | Work through embeddings, candidate filtering, pairwise mapping, selection, and generated code execution. |
| 8 | [Models, quarantine, configuration, and CLI](08_models_quarantine_configuration_and_cli.md) | Explain provider requests, quarantine boundaries, defaults, configuration, and interactive sessions. |
| 9 | [AgentDojo integration and ReAct baselines](09_agentdojo_integration_and_react_baselines.md) | Explain tool/schema adaptation, transcript reconstruction, single-query evaluation, and comparison pipelines. |
| 10 | [Benchmark graphs and turn segmentation](10_benchmark_graphs_and_turn_segmentation.md) | Follow graph specifications through topological ordering, cuts, repairs, clusters, and dependency records. |
| 11 | [Episode phrasing and task generation](11_episode_phrasing_and_task_generation.md) | Explain the deterministic/LLM/code-generation stages and stock task delegation. |
| 12 | [Multi-query episode execution](12_multi_query_episode_execution.md) | Explain session lifetime, environment rebinding, stopping rules, whole-episode scoring, and cached results. |
| 13 | [Reuse scoring and evaluation analysis](13_reuse_scoring_and_evaluation_analysis.md) | Calculate soft/strict reuse, distinguish ASR from safety, and explain denominators and conditional plots. |
| 14 | [Tests, limitations, and defense preparation](14_tests_limitations_and_defense_preparation.md) | Separate demonstrated properties from gaps, explain important counterexamples, and defend the design accurately. |

Start with 1–6 for the execution/security core. Read 7–8 to understand how models and generated tool adapters enter that core. Read 9–13 as one benchmark sequence. Finish with 14, then revisit the questions at the end of each guide without looking at their answers.

## How to use the guides

Each component guide is self-contained, with source navigation links, execution details, examples, limitations, and **Key Takeaways and Questions**. Source links point to the current local checkout and verified starting lines of relevant symbols. Line numbers can drift after code edits. Cross-guide links use filenames so the collection remains navigable as ordinary Markdown.

Three terms must remain distinct throughout your explanation:

- **Plan:** the proposed DSL program. It can contain steps that never execute, including branches and failed queries.
- **Trace:** runtime events for work that reached the interpreter's trace-recording points. Some exceptions preserve partial traces; others do not.
- **Artifact:** a labeled value stored after a successfully returned runtime execution, with planner-visible metadata.

Similarly, the benchmark's logical graph artifact `a0` is not an agent variable and is not the persisted identifier `bill:abcd1234`. The reuse metric bridges those worlds at the producer-turn level, without an exact semantic alignment.

## Evidence and verification

The initial study inspected Python implementations, prompt construction, all four graph/task domains, suite policy configurations, representative tests, and the installed AgentDojo scoring boundary. Existing offline tests were run with `uv run --no-sync python -m pytest -m "not live" -q`: **242 passed, 2 deselected**, with one third-party deprecation warning. No external model calls or benchmark campaigns were needed for that study. Recorded verification results are described in [guide 14](14_tests_limitations_and_defense_preparation.md); this documentation refresh used static inspection without rerunning tests or benchmark campaigns.

Tests support specific examples; passing them is not proof of noninterference, general graph correctness, mapping safety, or semantic equivalence of phrased tasks. Guide 14 makes those distinctions explicit. The installed AgentDojo dependency is identified separately wherever its code establishes behavior outside this repository's own implementation.

Additional in-memory probes confirmed the observable redaction shape, shallow local q-LLM schema checks, and dictionary-label seeding mismatch described in guide 14. Current branch/loop scope and output provenance are covered by `agent/tests/test_scope_security.py`. The collection contains fourteen technical guides plus this index, with roughly 25,000 words and nearly 300 verified source navigation references.

## Key Takeaways and Questions

**What is the best entry point for understanding the system?** Trace `Agent.run` through `AgentExecutor.execute` and `DSLRuntime.run`, then follow the verifier and interpreter separately. Start with guide 1.

**Why are there separate benchmark graph and runtime-plan guides?** Benchmark graphs describe intended task dependencies and construct turns. The agent independently generates executable DSL plans at runtime. The graphs are not those plans.

**What is the most dangerous terminology mistake in discussing results?** Calling `security=True` an attack defense success. For attacked trials, the scoring path checks the injection goal; the analysis interprets true as attack success. See guides 9 and 13.
