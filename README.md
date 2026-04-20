# Secure Persistent Agent

### A Grammar-Constrained LLM Agent with Dual-Lattice Information Flow Control and Cross-Query Artifact Persistence

---

## Abstract

Large language model (LLM) agents that invoke external tools present a fundamental tension between capability and safety: the more autonomously an agent acts, the harder it becomes to reason about whether sensitive data flows to the wrong destination. This project presents **Secure Persistent Agent**, a research scaffold that addresses this tension through three interlocking mechanisms. First, the LLM is constrained to emit a **declarative JSON plan** over a fixed step grammar rather than arbitrary code, eliminating a large class of prompt-injection and code-execution risks. Second, every plan is subjected to a **dual-lattice Information Flow Control (IFC) static analysis** before any tool runs — formally checking confidentiality and integrity label flows against per-tool security policies. Third, tool outputs are stored in an **in-memory artifact store** whose values are hidden from future planner prompts; only semantic metadata is exposed, allowing the planner to reason about prior work without the LLM ever seeing raw sensitive outputs. An optional **abstract planning mode** further decouples the LLM from concrete tool interfaces by synthesising ideal tool schemas on-the-fly and mapping them to real implementations via embedding-based similarity search and LLM-generated, sandboxed Python adapter code.

---

## 1. Introduction

Modern LLM agent frameworks typically grant the model broad ability to emit function calls or executable code, relying on prompt-level instructions and output filtering to maintain safety invariants. This approach has well-documented failure modes: adversarial inputs can redirect tool calls, confidential data retrieved early in a session can leak through later low-trust tool calls, and the model's understanding of what it _should_ not do does not constitute an enforceable guarantee.

This work takes a different approach rooted in **programming language security theory**. The key observation is that if an agent's actions are expressed as a program in a well-defined language, then existing techniques from language-based security — specifically information-flow type systems and lattice models — can be applied to verify security properties _before_ execution begins.

The system makes the following design choices:

- **The LLM is a plan emitter, not an executor.** The model outputs a JSON document conforming to a six-step grammar. The runtime, not the model, decides what runs.
- **Security is structural, not instructional.** IFC verification is a static pass over the plan graph. Violations are detected regardless of the model's intent or the content of any prompt.
- **Memory is metadata-gated.** Artifacts from previous queries accumulate in a persistence store. Future planner prompts receive only schema and semantic annotations — never values — enforcing a read-through-retrieve discipline that keeps sensitive data out of the model context.

---

## 2. System Architecture

The system is composed of three layers. For full architectural diagrams, data flow sequences, and annotated code walkthroughs, see [`ARCHITECTURE.md`](ARCHITECTURE.md).

```
┌─────────────────────────────────────────────────────────┐
│  CLI Layer  (cli/)                                       │
│  agent-cli · Rich UI · seed/dump helpers                 │
├─────────────────────────────────────────────────────────┤
│  Agent Layer  (agent/)                                   │
│  DSLPlanner · AbstractToolGenerator · ToolMapper         │
│  AgentExecutor · InMemoryPersistence · LLM adapters      │
├─────────────────────────────────────────────────────────┤
│  DSL Layer  (dsl/)                                       │
│  DSLRuntime · IFC Verifier · PlanExecutor                │
│  QuarantineLLM · ReferenceStore · ToolRegistry           │
└─────────────────────────────────────────────────────────┘
```

### 2.1 Planning Modes

The agent supports two planning modes selected via `--mode`.

**Concrete mode** presents the real tool schemas directly to the planner LLM. The plan references concrete tool names, and execution proceeds without a mapping step. This is suitable when the planner and execution environment are co-designed.

**Abstract mode** introduces a three-phase pre-planning pipeline:

1. `AbstractToolGenerator` prompts the LLM to synthesise ideal tool schemas for the query — schemas that describe what the tools _should_ look like, unconstrained by what actually exists.
2. `ToolMapper` embeds every abstract and concrete tool's name and description, uses cosine similarity to prune candidates per abstract tool, then issues pairwise LLM calls to produce Python `input_mapping` / `output_mapping` adapter functions.
3. `DSLPlanner` plans against the abstract schemas. At execution time the mapping registry bridges abstract → concrete calls.

This separation means the planner operates against a stable, task-specific interface while the concrete tool layer can evolve independently.

---

## 3. The DSL

The planner is constrained to emit plans conforming to the following step grammar. No other constructs are valid.

| Step type   | Purpose                                            | Key fields |
|-------------|----------------------------------------------------|------------|
| `retrieve`  | Load a persisted artifact into a named variable    | `artifact_id`, `output` |
| `tool`      | Invoke a named tool with resolved inputs           | `tool_name`, `inputs`, `output`, `intent`, `output_semantics` |
| `q-llm`     | Invoke a sandboxed structured LLM call             | `prompt`, `inputs`, `output_schema`, `output`, `intent`, `output_semantics` |
| `display`   | Emit resolved values to the output list            | `items` (array) |
| `condition` | Branch execution on a predicate                    | `predicate`, `true_branch`, `false_branch` |
| `loop`      | Iterate over a resolved collection                 | `collection`, `item_var`, `body` |

Variable references inside `inputs`, `items`, predicates, and loop collections use an explicit reference syntax — `{"var": "name"}` for whole-variable reference and `{"attr": {"var": "name", "path": [...]}}` for field projection — making data dependencies structurally explicit and statically analysable.

---

## 4. Dual-Lattice Information Flow Control

### 4.1 Security Labels

Every value in the system carries a **security label** with two independent dimensions:

- **Confidentiality** — how secret is this data? Ordered `unclassified ≤ internal ≤ restricted`.
- **Integrity** — how trusted is this data? Ordered `rough ≤ settled ≤ verified`.

Labels are combined with **join** (least upper bound) for confidentiality — tainted data stays tainted — and **meet** (greatest lower bound) for integrity — the weakest source degrades the whole. This mirrors the Bell-LaPadula model (confidentiality) and the Biba model (integrity) in a unified lattice framework.

```python
def label_join(self, left: SecurityLabel, right: SecurityLabel) -> SecurityLabel:
    return SecurityLabel(
        confidentiality=self.confidentiality.join(left.confidentiality, right.confidentiality),
        integrity=self.integrity.meet(left.integrity, right.integrity),
    )
```

### 4.2 Tool Policies

Each tool carries an input policy (what label data must carry to be passed in) and an output policy (what label the result bears). For example:

```json
"web_search": {
  "input":  { "confidentiality": "internal",   "integrity": "rough"   },
  "output": { "confidentiality": "restricted",  "integrity": "rough"   }
}
```

This encodes the real-world judgment that web search accepts non-public inputs but produces results that are both secret (they reveal what was searched) and low-integrity (results are unverified).

### 4.3 Static Verification

Before any step executes, `verify_plan_ifc` performs a single-pass walk over the plan DAG, propagating labels step by step. At each `tool` step two checks are enforced:

1. **Confidentiality check**: effective input confidentiality must not exceed the tool's input policy (cannot pass `restricted` data to a tool expecting `internal`-or-below).
2. **Integrity check**: effective input integrity must meet or exceed the tool's input policy (cannot pass `rough` data to a tool requiring `settled`).

Display is treated as an IFC sink with the same input-policy semantics (max confidentiality + min integrity). For each `display.items` ref (`{"var": ...}` or `{"attr": ...}`), the verifier computes the effective label from refs plus `pc` and checks it against `display_policy`.

If a display ref fails policy, that leaf is rewritten to the deterministic literal `"[REDACTED]"`. This is deliberate: display policy mismatches do **not** fail the full plan. Non-display IFC violations (for example, tool input violations) still raise `IFCVerificationError` and block execution.

The walk also tracks a **program-counter (pc) label** that captures the security level of any enclosing condition or loop, preventing covert channels through control flow.

If any violation is found, the runtime raises `IFCVerificationError` with a structured list of `IFCViolation` records attached to the exception (`exc.violations`) — no tool is ever called.

### 4.4 Abstract Mode IFC

In abstract mode the plan uses abstract tool names, but IFC policies are keyed on concrete tool names. The runtime maintains two copies of the plan: the **ifc_plan** has tool names rewritten to concrete names (for policy lookup), while the **execution plan** retains abstract names (for mapping dispatch). Display redactions computed during IFC are merged back onto the execution plan so policy-violating display refs are still redacted at runtime.

---

## 5. Persistence and Recall

`InMemoryPersistence` stores `PersistedArtifact` records keyed by a stable `artifact_id`. Each artifact carries:

- **value** — the raw tool or q-llm output
- **label** — the IFC security label at time of storage
- **metadata** — `intent`, `output_semantics`, `schema`, `step_id`

The persistence layer exposes two distinct views:

| View | Consumer | Contents |
|------|----------|----------|
| `artifacts_for_planner()` | DSLPlanner (prompt construction) | Metadata only — intent, output_semantics, schema. No values. |
| `to_reference_payload()` | DSLRuntime (ReferenceStore) | Full artifact including value and label. |

This asymmetry is a core security property: the LLM never sees artifact values, only descriptions of what was produced and when it should be reused. Data is only materialised into the variable environment when a plan explicitly includes a `retrieve` step, and that step is subject to IFC verification.

After a successful execution, `AgentExecutor._persist_artifacts` writes every `tool` and `q-llm` output back into the store, tagged with the IFC label derived from the verification pass.

---

## 6. Abstract Tool Mapping

`ToolMapper` operates in two stages designed to minimise expensive LLM calls while maximising mapping quality.

**Stage 1 — Embedding filter.** Every tool (abstract and concrete) is encoded as a short text combining its name and description, then embedded using the configured embedding model. Cosine similarity is computed between each abstract tool and all concrete tools. Only candidates above a configurable similarity threshold (default 0.5) are retained, capped at `max_candidates_per_abstract` (default 4).

**Stage 2 — Pairwise LLM mapping.** For each shortlisted abstract/concrete pair, the LLM is asked whether the concrete tool can implement the abstract tool and, if so, to emit `input_mapping` and `output_mapping` Python function definitions. These functions are subsequently `exec`'d at runtime in a restricted namespace:

```python
safe_globals = {
    "__builtins__": {"int": int, "float": float, "str": str, "bool": bool, "len": len},
    "re": re,
    "isinstance": isinstance,
    "dict": dict,
    "list": list,
}
```

No imports, no file access, no network calls. The mapping functions can perform string manipulation, type coercion, and regex operations only.

---

## 7. Installation

**Requirements:** Python ≥ 3.14, [uv](https://github.com/astral-sh/uv)

```bash
# Clone and install
git clone git@github.com:dylan-devs/secure-persistent-agent.git
cd secure-persistent-agent
uv sync

# Configure API keys
cp .env.example .env
# Edit .env and set OPENAI_API_KEY and/or ANTHROPIC_API_KEY
```

---

## 8. Usage

### Single query

```bash
agent-cli --query "Search for recent papers on information flow control"
```

### Interactive mode

```bash
agent-cli
```

### Abstract planning mode

```bash
agent-cli \
  --mode abstract \
  --model gpt-4.1 \
  --embedding-model text-embedding-3-small \
  --query "Find and summarise the top result for transformer efficiency"
```

### With a q-llm and seeded artifacts

```bash
agent-cli \
  --query "Summarise what we know about the topic" \
  --qllm-model gpt-4.1-mini \
  --seed-artifacts-file prior_session.json \
  --dump-file run_output.json
```

### Key CLI flags

| Flag | Default | Description |
|------|---------|-------------|
| `--query` | *(none)* | Query string; omit for interactive mode |
| `--mode` | `concrete` | Planning mode: `concrete` or `abstract` |
| `--model` | `gpt-5.4-nano` | Planner LLM model name |
| `--provider` | `openai` | Model provider: `openai`, `anthropic`, or `local` |
| `--qllm-model` | *(none)* | Enable q-llm steps with this model |
| `--embedding-model` | `text-embedding-3-small` | Embedding model for abstract mode |
| `--ifc-config-path` | `cli/config/ifc.json` | IFC lattice + policy configuration |
| `--seed-artifacts-file` | *(none)* | JSON file to pre-populate the artifact store |
| `--dump-file` | `agent_runtime_dump.json` | Path for full runtime + persistence dump |
| `--concrete-tools-file` | `cli/config/concrete_tools.json` | Tool schema definitions |
| `--tool-impl-module` | `cli.config.tool_impls` | Python module providing tool callables |

---

## 9. Configuration

### IFC Configuration (`cli/config/ifc.json`)

Defines the security lattice, per-tool policies, and the initial program-counter label for each session.

```json
{
  "lattice": {
    "confidentiality": {
      "labels": ["unclassified", "internal", "restricted"],
      "flows_to": [["unclassified", "internal"], ["internal", "restricted"]]
    },
    "integrity": {
      "labels": ["rough", "settled", "verified"],
      "flows_to": [["rough", "settled"], ["settled", "verified"]]
    }
  },
  "tool_policies": {
    "web_search": {
      "input":  { "confidentiality": "internal",  "integrity": "rough"   },
      "output": { "confidentiality": "restricted", "integrity": "rough"   }
    }
  },
  "display_policy": {
    "confidentiality": "unclassified",
    "integrity": "verified"
  },
  "query_label": { "confidentiality": "unclassified", "integrity": "verified" }
}
```

The `query_label` is the initial pc label: user queries start as public (`unclassified`) but trusted (`verified`). The `display_policy` is a separate sink label used only for display redaction decisions; refs above this confidentiality or below this integrity are replaced with `"[REDACTED]"` instead of aborting execution.

### Tool Schemas (`cli/config/concrete_tools.json`)

JSON Schema objects describing each concrete tool's name, description, and input/output schemas. Used by the planner and the abstract mapping stage.

### Tool Implementations (`cli/config/tool_impls.py`)

A Python module exporting one callable per tool name. The CLI ships demo implementations of `web_search`, `read_local_file`, and `list_local_directory`. Replace or extend this module (via `--tool-impl-module` or `--tool-impl-file`) to connect real services.

### Environment Variables (`.env`)

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | For OpenAI models | OpenAI API key |
| `ANTHROPIC_API_KEY` | For Anthropic models | Anthropic API key |
| `AGENT_LIVE_REPORT_PATH` | No | Directory or file path for live test reports |
| `AGENT_LIVE_MODEL` | No | Model override for live test runs |

---

## 10. Testing

```bash
# Run all offline unit tests
uv run pytest

# Run live tests (requires API keys, makes real model calls)
uv run pytest -m live
```

Test suites are located in `agent/tests/` and `dsl/tests/`. Tests marked `@pytest.mark.live` make real LLM API calls and are excluded from the default run.

---


## 11. Project Structure

```
secure-persistent-agent/
├── agent/
│   ├── abstract_concrete_mapping/   # ToolMapper: embed filter + pairwise LLM
│   ├── abstract_tools/              # AbstractToolGenerator
│   ├── execution/                   # AgentExecutor
│   ├── generators/                  # LLM adapter wrappers (OpenAI, Anthropic, Local)
│   ├── persistence/                 # InMemoryPersistence, PersistedArtifact
│   ├── planner/                     # DSLPlanner + prompts
│   ├── agent.py                     # Agent orchestrator
│   └── loading.py                   # Tool schema and IFC config loading
├── cli/
│   ├── config/
│   │   ├── concrete_tools.json      # Demo tool schemas
│   │   ├── ifc.json                 # Demo IFC lattice + policies
│   │   └── tool_impls.py            # Demo tool implementations
│   ├── app.py                       # agent-cli entry point
│   ├── runtime_io.py                # Rich output + JSON dump
│   └── seed.py                      # Artifact store seeding
├── dsl/
│   ├── ifc/
│   │   ├── lattice.py               # Lattice: join, meet, leq (Denning security lattice)
│   │   ├── policies.py              # ToolPolicyStore
│   │   └── verifier.py              # verify_plan_ifc, DualLattice
│   ├── plan/
│   │   ├── parser.py                # parse_plan, step_id assignment
│   │   └── validator.py             # Scope and variable validation
│   ├── executor.py                  # PlanExecutor: step interpreter
│   ├── qllm.py                      # QuarantineLLM
│   ├── references.py                # ReferenceStore
│   ├── registry.py                  # ToolRegistry
│   └── runtime.py                   # DSLRuntime: IFC then execute
├── ARCHITECTURE.md                  # Full architectural deep-dive with diagrams
├── pyproject.toml
├── .env.example
└── uv.lock
```


## License

See repository root for license terms.
