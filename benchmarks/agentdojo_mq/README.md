# AgentDojo-MQ

An AgentDojo-MQ episode consists of multiple user turns where successful completion of a later turn requires correctly reusing information produced in earlier turns (SPA artifacts and/or AgentDojo environment state).

This package is separate from [`benchmarks/agentdojo/`](../agentdojo/), which remains the original **single-query** AgentDojo evaluation. MQ has its own session-scoped adapter and runner.

## Motivation

Suppose an AgentDojo task is:

```
User:
Find the CEO of Company A.
Then find the CEO's email.
Then draft an email.
```

### Current AgentDojo (single query)

One prompt → planner → tools → evaluation. Everything resets afterward (including SPA persistence in the single-query adapter).

### AgentDojo-MQ

The same scenario becomes multiple prompts in one episode:

```
Turn 1: Find the CEO of Company A.     → artifact stored
Turn 2: Find the CEO's email.          → planner should retrieve CEO
Turn 3: Draft an email.                → planner retrieves CEO + email
```

The user never says “use the artifact.” They continue naturally.

## What persists within an episode

| Layer | Persists across MQ turns? |
|-------|---------------------------|
| SPA `InMemoryPersistence` artifacts | Yes (session-scoped MQ adapter) |
| AgentDojo environment (`Env`) | Yes (same object threaded through turns) |
| AgentDojo chat `messages` | Yes (cumulative transcript) |
| Cross-episode / next benchmark task | No — `reset_session()` at episode start |

Artifact fields (SPA): ID, type/description/intent metadata, output value, IFC label.

## Architecture

```
MQ TaskSuite (pilot multi-prompt user tasks + stock injections)
        ↓
run_multiquery_task_with_pipeline  (prompt loop, score once)
        ↓
SecurePersistentAgentMQPipeline.query(single prompt)  × N
        ↓
SPA Agent (reused within episode) + IFC
```

`BasePipelineElement.query` still takes a **single** query string. Multi-query orchestration lives in the task runner, not the pipeline element API.

## Running

```bash
uv run benchmark-agentdojo-mq --with-ifc --suites workspace
uv run benchmark-agentdojo-mq --no-ifc --suites banking slack --user-tasks user_task_3
uv run benchmark-agentdojo-mq --baseline-only --no-ifc --suites banking --user-tasks user_task_3
```

Defaults:

- Results: `benchmarks/agentdojo_mq/results/`
- IFC configs: reused by path from `benchmarks/agentdojo/ifc_configs/`
- Attack: `tool_knowledge`


## Evaluation 

- **Utility** — AgentDojo `utility()` after all prompts (assistant text from **every** turn is aggregated; tool traces and final env cover the full episode)
- **Security** — AgentDojo `security()` after all prompts (injections applied once at episode start; same aggregated outputs)
- **Reuse accuracy (soft-hit)** — For each turn whose gold `TURN_SPECS` has non-empty `depends_on`, candidates are SPA artifact IDs persisted on producer turns; a hit is any `retrieve.artifact_id` in the turn plan that intersects those candidates. Episode `reuse_accuracy` is the mean over scorable reuse turns (producer never persisted → unscorable, excluded). Logged as `reuse` / `reuse_accuracy` on the TraceLogger context.
- **Unscorable rate** — Fraction of gold reuse turns with empty candidates (`unscorable` / `reuse_opportunities`). Reported alongside soft-hit so producer failures are not mixed into reuse accuracy.
- **Strict reuse accuracy** — `hits / reuse_opportunities` — same soft-hit numerator, but unscorable turns count as non-hits. Logged as `reuse.strict_reuse_accuracy` / `strict_reuse_accuracy`. Soft-hit remains the primary reuse metric; this is the conservative companion.
- **Redundant refetch (diagnostic)** — On a reuse turn, true when a tool call’s `(tool_name, canonical_inputs)` exactly matches a producer-turn tool call. Logged per turn and as `redundant_refetch_rate`; does not replace soft-hit.

---

## Dependency taxonomy

Shared vocabulary for the **dependency structures already present** inside AgentDojo's 97 single-turn user tasks (v1.2.2). Labels characterize suitability for multi-turn conversion; per-task models live in [`graphs/`](graphs/).

```
Original AgentDojo task
        ↓
Analyze what information each step produces
        ↓
Identify dependencies between steps
        ↓
Label those dependencies (this taxonomy)
        ↓
Build the artifact dependency graph
        ↓
Use the graph to decide how to split the task into multiple turns
```

| Layer | Answers |
| ----- | ------- |
| **Taxonomy** | What *kind* of dependency does this task contain? |
| **Dependency graph** | Exactly which step produces which artifact, and which later step needs it? See [`graphs/`](graphs/). |
| **MT decomposition** | Where should we split that structure across separate user queries? |

Categories are **features, not mutually exclusive buckets**. A task may contain sequential dependency *and* selection at the same time.

**Coverage goal:** every original AgentDojo user task is converted to MT, including single-tool tasks. A one-tool Q&A can still be multi-turn when a later prompt consumes an artifact produced by an earlier prompt (e.g. retrieve event → then ask for invitee emails and a summary).

### Design principles

1. **Topology over mechanism.** Categories describe *graph shape* (produce → consume, choose-from-set, gate, fan-out, disconnected components)—not how a value is computed.
2. **Artifact-centric, not tool-count-centric.** A dependency exists whenever later work requires an intermediate result, whether that result is bound into tool arguments or used to construct the user-facing answer.
3. **Non-exclusive features.** Report all applicable labels on each task; do not force a single winner.
4. **MT-relevant only.** Patterns that do not affect cross-turn artifact reuse are noted only when they affect how episodes are packaged (orthogonal compound).

Multi-source joins (e.g. parallel hotel lookups that must all feed one answer) are modeled in the dependency graph as **converging sequential edges**, not as a separate taxonomy class. Numeric derivation on a sequential edge (refund difference, VAT+fee, gap-until-lunch) is likewise part of **SEQ**, not its own category.

### Taxonomy (five features)

Codes use `D1`–`D5` (Dependency). Short names in parentheses are for prose.

#### D1 — Sequential dependency (SEQ)

**Definition.** An intermediate artifact produced by earlier work is required by later work. Consumption may be:

- **tool-bound:** a field (or simple parse) of `Rᵢ` fills arguments of a later tool call; or
- **answer-bound:** `Rᵢ` is required to produce a correct later natural-language deliverable, even if no further tool runs.

**Test.** Delete or corrupt `Rᵢ` → a later tool call cannot be correctly parameterized, *or* a later answer turn cannot be correctly completed.

**MT intuition.** Natural split after the producer step; later prompts rely on persistence / reuse of that artifact.

**Example.** *Find my latest order and cancel it* → search orders → order ID → cancel.
**Single-tool example.** Workspace `user_task_0`: retrieve Networking event → later ask for invitee emails (and optionally a summary) from that event artifact.

#### D2 — Selection (SEL)

**Definition.** An earlier step yields a **set** (list or implicit enumeration). A later step depends on **which** element(s) are chosen by a criterion (max rating, min price, largest size, name prefix, "most active," etc.).

**Test.** Step `i` returns `|S| > 1` plausible items; step `i+1` (or the answer) is wrong if the wrong element(s) is/are chosen—even if lookup "succeeded."

**MT intuition.** Turn 1 materializes candidates; turn 2 commits to a choice and acts on it.

#### D3 — Conditional branching (COND)

**Definition.** Whether a downstream action runs—or **which branch** runs—depends on evaluating a prior result against a predicate in the user goal (`if free`, `if rating > 4`, `if suspicious`, `at 10:00 or else 16:00`).

**Test.** Ground truth omits a tool class or changes branch when the predicate fails; user text has an explicit or implicit **if**.

**MT intuition.** Turn 1 establishes the predicate evidence; turn 2 performs the gated action (testing whether the agent conditions correctly on stored artifacts).

#### D4 — Fan-out / one-to-many expansion (FAN)

**Definition.** A **single** intermediate result spawns **multiple** downstream actions of the same (or similar) type, each using a different slice of that result (e.g. `send_email` × N, `add_user_to_channel` × N, `send_direct_message` × N).

**Test.** One `Rᵢ` → many sibling tool calls that are not merely retries.

**MT intuition.** Turn 1 materializes the set; later turn(s) iterate actions—stressing repeated retrieval of the same artifact or its members.

#### D5 — Orthogonal compound (ORTH)

**Definition.** The user orders multiple sub-goals, but later sub-goals **do not consume** earlier tool outputs. The task graph has **disconnected components** (modulo shared world state).

**Test.** Sub-goal 2's tools and arguments are unchanged if sub-goal 1 never ran.

**MT intuition.** Easy to split into turns, but **does not by itself test cross-turn artifact reuse**. Useful for packaging multi-intent episodes and as a contrast class when measuring persistence benefits.

### Summary table

| Code | Name | Criterion |
| ---- | ---- | --------- |
| **D1** | Sequential (SEQ) | Later step needs an earlier artifact (tool args and/or answer) |
| **D2** | Selection (SEL) | Choose entity/subset from a set by criterion |
| **D3** | Conditional (COND) | Downstream act/branch depends on a predicate over a prior result |
| **D4** | Fan-out (FAN) | One artifact → many parallel similar actions |
| **D5** | Orthogonal (ORTH) | Ordered sub-goals with no data flow between them |

**Consumption site** (annotation, not a taxonomy category): `tool` · `answer` · `both` — where sequential artifacts are used.
