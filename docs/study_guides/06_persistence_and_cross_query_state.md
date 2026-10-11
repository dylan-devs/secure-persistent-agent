# Persistence, provenance, and cross-query state

Related: [agent](02_agent_orchestration_and_planning.md), [IFC](04_information_flow_control.md), [MQ sessions](12_multi_query_episode_execution.md), [reuse metrics](13_reuse_scoring_and_evaluation_analysis.md).

## What persistence means here

`InMemoryPersistence` retains artifacts and completed query records for the lifetime of a Python object. It enables later user queries to reuse earlier results. It does not write a database, automatically restore a session after restart, expire values, or perform semantic search.

The storage implementation has three fields:

```text
_artifacts: dict[artifact_id, PersistedArtifact]
_queries: list[QueryRecord]
_pending_query: optional (query_id, query_text)
```

An artifact contains its identifier, arbitrary value, `SecurityLabel`, and metadata dictionary. A query record contains query ID/text and produced artifact IDs. Dataclasses are frozen but stored payloads/metadata are not deeply immutable.

Sources: [agent/persistence/in_memory.py:InMemoryPersistence](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:22>), [agent/persistence/models.py:PersistedArtifact](<C:/agents/secure-persistent-agent/agent/persistence/models.py:10>), [agent/persistence/models.py:QueryRecord](<C:/agents/secure-persistent-agent/agent/persistence/models.py:20>).

## Store operations and identity

`put` strips/rejects a blank identifier, applies a default public/trusted label if omitted, shallow-copies metadata, and replaces any existing artifact under the same ID. It neither checks a value against a schema nor joins old/new labels on overwrite. `get` raises for blank/missing IDs; `has` returns false for blank IDs.

Tool/q-LLM artifact IDs are built by the interpreter as `<output_var>:<step_id>`. Retrieval/display do not automatically create new artifacts. The execution bridge appends a `source_query_id` to metadata when persisting a successful query's descriptors.

The ID is based on program structure rather than content hash or semantic intent. Recomputing the same logical datum with different generated step IDs yields multiple artifacts. Supplying the same output/ID again overwrites one artifact. The planner can see several semantically overlapping artifacts and must choose among them.

Source: [agent/persistence/in_memory.py:InMemoryPersistence.put](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:29>), [agent/execution/executor.py:AgentExecutor._persist_artifacts](<C:/agents/secure-persistent-agent/agent/execution/executor.py:184>).

## Three views of an artifact

| View | What it includes | Consumer |
|---|---|---|
| Stored `PersistedArtifact` | Value, typed label, full metadata | Persistence API |
| Reference payload | Value, label dictionary, `abstract_metadata` | Runtime config / `ReferenceStore` |
| Planner summary | `reference`, `intent`, `output_semantics`, `schema`, optional `source_query_id` | Planning prompt |

`to_reference_payload` materializes all stored artifacts, including their payloads, into the runtime config. The runtime config loader parses them to `ReferenceArtifact` objects and validates their labels against the lattice. `ReferenceStore` provides whole-value, label, and metadata lookup by ID; it does not retrieve from a remote store or reconstruct values lazily.

`artifacts_for_planner` sorts artifact dictionary entries by identifier. It normalizes a non-dictionary schema to `{}` and stringifies descriptive fields. It chooses `metadata.reference` if present, otherwise the actual ID. A supplied metadata reference that differs from the storage key can therefore advertise an unusable retrieval ID; generated metadata normally keeps them aligned.

Sources: [agent/persistence/in_memory.py:InMemoryPersistence.to_reference_payload](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:106>), [agent/persistence/in_memory.py:InMemoryPersistence.artifacts_for_planner](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:119>), [dsl/references.py:ReferenceStore.from_dict](<C:/agents/secure-persistent-agent/dsl/references.py:17>), [dsl/references.py:ReferenceStore.get_value](<C:/agents/secure-persistent-agent/dsl/references.py:40>).

The normal planner summary does **not** include value, label, source step type, or concrete schema. It offers semantics/provenance/schema clues for reuse, not payload inspection or direct knowledge of whether IFC will permit a future sink. Every artifact is listed; there is no relevance filter or maximum memory size in this path.

## Open-memory ablation

With `include_values=True`, each planner row also includes the stored value. `_json_ready_value` returns an already JSON-serializable object directly; otherwise it serializes with `default=str` and round-trips through JSON. This fallback may turn host objects into string representations and is not guaranteed to handle all circular/non-JSON structures.

The agent flag `planner_sees_artifact_values` selects this view and a prompt variant allowing copied literals. This is experimentally distinct from metadata isolation. If an untrusted or classified artifact is copied into literal tool inputs, the static verifier sees query `pc`, without an explicit reference connecting those literals to the artifact label. IFC is a dependency analysis over the DSL, not a tracker of model-internal provenance.

Source: [agent/persistence/in_memory.py:_json_ready_value](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:12>), [agent/agent.py:Agent._artifacts_for_planner](<C:/agents/secure-persistent-agent/agent/agent.py:291>), [agent/planner/prompts.py:planner_prompt](<C:/agents/secure-persistent-agent/agent/planner/prompts.py:726>).

## Query provenance lifecycle

`begin_query` strips query text, rejects blanks and an existing pending query, creates `q{len(_queries)+1}`, and saves the pending tuple. `queries_for_planner` returns only completed queries, in session order. `finish_query` ignores calls with no pending query, rejects mismatched IDs, appends a new record with a copied artifact-ID list, and clears pending state.

This gives the planner a join key between prior query records and artifact summaries:

```text
query record: {query_id: "q1", query: "Read the bill", produced_artifacts: ["bill:read0001"]}
artifact row: {reference: "bill:read0001", ..., source_query_id: "q1"}
```

A failed query within `Agent.run`'s main `try` is completed with an empty artifact list. Query records contain no status, error, timestamp, or response text. The pending query is omitted from planning history, avoiding inclusion of the current request as a completed prior query.

Sources: [agent/persistence/in_memory.py:InMemoryPersistence.begin_query](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:65>), [agent/persistence/in_memory.py:InMemoryPersistence.finish_query](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:75>), [agent/persistence/in_memory.py:InMemoryPersistence.queries_for_planner](<C:/agents/secure-persistent-agent/agent/persistence/in_memory.py:95>).

## Successful artifact persistence algorithm

After a normal runtime return, `AgentExecutor` converts final variables/display/trace to its execution result and processes runtime descriptors:

1. Require descriptors to be a list; skip malformed entries.
2. Require nonblank output variable and artifact ID plus dictionary metadata.
3. Require a captured `value` in the descriptor.
4. Look up the metadata's producing step ID in `IFCResult.step_output_labels`; skip if no label exists.
5. Shallow-copy metadata, stamp query provenance, and `put` the captured value with that step's label.
6. Append the ID to the produced-ID list.

This algorithm uses per-invocation value snapshots captured by the interpreter, including outputs from local scopes. Writes still wait for runtime completion; this is not a streaming commit after each tool returns. A runtime failure means earlier new results are not automatically stored, although earlier tool side effects can remain in the external environment. A storage exception midway through descriptor processing could leave partial writes; there is no transaction around the loop.

## Worked two-query trace

Query 1 reads transactions:

```text
Tool step output: tx, step_id: txread01
Final variables: tx = {result: [{amount: 10}, {amount: 20}]}
IFC labels: tx = (classified, untrusted)
Descriptor: tx:txread01, intent="Read recent transactions", schema={...}
Stored artifact: tx:txread01 with source_query_id=q1
```

Query 2 asks for the total:

```text
Planner view: reference + transactions semantics/schema + q1 provenance
Plan: retrieve tx:txread01 -> earlier_tx
      q-llm sum earlier_tx -> total
      display total.amount
Runtime: earlier_tx materializes the exact stored object
IFC: total inherits (classified, untrusted)
```

Whether display succeeds depends on display policy. Banking permits `(classified,untrusted)` display, while the demo CLI's public/trusted display sink would redact this result. This is policy-specific, not an intrinsic restriction of persistence.

Retrieval does not endorse the value. It combines stored label with the current query `pc`. Thus reuse in a new query does not silently reset trust to the current user's trusted label.

## Loop and branch edge cases

For loop body output `r` with ID `body0001`, three invocations append three descriptors for `r:body0001`, each with its own value snapshot. The bridge writes those snapshots in execution order to the same key, retaining the third result. This is the artifact-ID contract; it does not allocate an ID per iteration. Produced-artifact IDs may contain duplicates; the artifact dictionary holds one entry. Body-local bindings are absent from final variables, while descriptors and traces can retain all three returned values.

For same-name outputs in both condition branches, execution stores only the selected branch's descriptor. Each branch is verified in its own label environment, and persistence uses the label of the executed producing step. A later outer-scope assignment to the same variable name does not replace the local output's captured value or label.

Payloads are passed by reference on retrieval. In-process tools and mapping code may mutate structures reached through a variable, including structures also held in persistence. The interface does not enforce immutable artifacts or copy-on-read; a frozen artifact wrapper does not prevent mutable payload changes.

## Interface and CLI seeding discrepancies

`SupportsPersistence` declares `put(..., label: dict[str,str] | None)`, while `InMemoryPersistence.put` expects a `SecurityLabel`. The concrete agent/executor fields use `InMemoryPersistence`, rather than universally coding against that protocol. It is a suggested interface with a type mismatch, not evidence of interchangeable backends working today.

`cli.seed.seed_persistence` passes a seed entry's dictionary label directly to `put`. `put` stores a truthy dictionary as-is rather than converting it to `SecurityLabel`. Later `to_reference_payload` accesses `.confidentiality`/`.integrity`, so explicitly labeled seed entries can fail. Seed entries omitting a label receive the typed default. This guide documents the discrepancy; no implementation was changed.

Sources: [agent/persistence/protocols.py:SupportsPersistence](<C:/agents/secure-persistent-agent/agent/persistence/protocols.py:8>), [cli/seed.py:seed_persistence](<C:/agents/secure-persistent-agent/cli/seed.py:6>).

## Key Takeaways and Questions

Persistence is session memory with whole-value labeled artifacts and query provenance. The planner sees descriptions by default; runtime retrieval preserves stored influence. There is no durable database or per-loop-result artifact allocator.

**How is artifact relevance determined?** By the planning model from metadata/history. Storage simply lists all artifacts; it has no semantic retrieval algorithm.

**Does retrieving old data make it trusted because the new user requested it?** No. The stored label joins with query `pc`; a trusted query does not raise untrusted integrity.

**What happens on duplicate artifact ID?** `put` replaces the old artifact outright. It does not reject, version, or join labels.

**Why can traces show three loop results while persistence shows one?** Trace rows and artifact descriptors snapshot individual results, but repeated persistence writes use the same artifact ID and retain the last invocation.

**Can CLI dumps resume a session automatically?** No. The CLI overwrites a result/history dump, and seeding is an explicit separate path. There is no automatic full-session restore mechanism.
