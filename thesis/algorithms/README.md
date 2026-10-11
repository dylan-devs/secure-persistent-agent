# Thesis algorithms

These four algorithms follow the thesis description of SPA, including the Word equations, with the requested implementation-aligned revisions: full DSL validation follows abstract mapping, repeated producing steps retain their latest executed output, and display redaction recurses through inline containers. They use the conference paper's presentation style: ruled captions, explicit Input and Output fields, numbered statements, indentation, and vertical scope guides. The plan remains `P`; verification returns labels separately, rather than introducing a labeled plan.

| File | Algorithm |
| --- | --- |
| [overall_pipeline.tex](overall_pipeline.tex) | SPA query processing pipeline |
| [ifc_check.tex](ifc_check.tex) | Static information flow verification |
| [execution.tex](execution.tex) | Verified plan execution |
| [artifact_store_update.tex](artifact_store_update.tex) | Artifact store update |

[preview.tex](preview.tex) is an independent review document. `algorithm_style.tex` loads `algorithm2e` and supplies the shared formatting and helper names. Neither file is imported by the thesis. The existing Word document, thesis chapters, main document, and formatting configuration were left unchanged.

The compiled [four-page preview](build/preview.pdf) has one algorithm per page. All four pages were rendered and visually checked. The source fragments contain exactly four numbered algorithms; the recursive procedures are local parts of the IFC and execution algorithms.

[prose_updates.md](prose_updates.md) identifies the affected thesis passages and supplies three alternative replacements for each. The thesis prose has not been edited.

## Notation

The symbols follow the current thesis, rather than the older conference notation.

| Symbol | Meaning |
| --- | --- |
| `Σ = (Σμ, Σω, Σλ)` | Linked artifact metadata, payload, and label views |
| `α`, `εα` | A persistent reference; the reference carried by an artifact candidate |
| `P`, `Pt`, `Pe`, `Pb` | A plan, its true and else branches, and a loop body |
| `λ(x)`, `λq`, `pc` | A value label, the configured query label, and the control-context label |
| `L[id(s)]` | The verified output label of a producing step; auxiliary bookkeeping, separate from the plan |
| `Ω`, `D`, `A`, `τ`, `V` | Scoped runtime variables, display buffer, latest candidates indexed by artifact reference, execution trace, and redaction records |
| `T`, `M`, `E` | Planner tool catalog, concrete bindings with transformations and schemas, and execution policies |
| `H`, `idq` | Completed query records and the current query identifier |
| `ι`, `ς`, `ψ`, `σ` | Planner-authored intent, output semantics, Q-LLM prompt, and output schema |

Step fields are projections of the thesis's step tuples: `sα` is the retrieve reference; `sx` is an output or loop variable; `sf` is a concrete tool name; `so` is the tool argument object; `sv` is the Q-LLM input list, display item list, or loop collection; `sp` is a predicate. `sPt`, `sPe`, and `sPb` denote nested plans. Every written step has one stable identifier, including a step executed repeatedly inside a loop.

The product operation combines confidentiality by join and integrity by meet:

`(c1, i1) ⊔λ (c2, i2) = (c1 ⊔C c2, i1 ⊓I i2)`.

`Allow(ℓ, d)` holds exactly when `C(ℓ) ⊑C C(d)` and `I(d) ⊑I I(ℓ)`. Tool inputs use `λin(f)` as `d`; display uses `λdisp`.

## Helper contracts

- **Labels of expressions.** A literal carries `λq`. A variable or projection carries the variable's whole-value label. Labels of inline arrays and objects combine their component labels recursively; an empty combination has identity `(⊥C, ⊤I)`. A predicate's label combines its operands without evaluating the predicate. Every effective label includes `pc`. Missing labels cause verification failure.
- **Scope and recursive procedures.** `Check` shares `L`, `V`, and the copied plan, but each branch and loop body receives a copied label environment. `Run` shares `D`, `A`, and `τ`, but each selected branch and each iteration receives its own copied variable environment. Nested bindings never escape. Both written branches are checked statically; only the selected branch executes. A loop body is checked once, then executed in collection order.
- **Planning and binding.** `ParsePlan` parses the planner's JSON, checks the basic plan structure and supported step forms, and assigns unique step identifiers. `MapTools` associates every used abstract capability with a concrete endpoint or raises an error. Full `VerifyDSL` checks scope, required fields, predicates, and annotations after this mapping stage. `BindTools` then substitutes the concrete names while retaining identifiers and abstract interfaces in `M`; it is an identity operation in concrete mode. The planner receives only the query, applicable catalog, artifact metadata, prior queries, and the fixed DSL instructions.
- **Display redaction.** `DisplayLeaves(sv)` recursively visits the syntactic inline lists and ordinary objects in the display expression, returning a snapshot of `(path, leaf)` pairs. Literals, variable references, and projection references are leaves; a referenced runtime object is never expanded. Lists retain their order and ordinary objects retain their keys, while failing leaves are replaced with `[REDACTED]`. Empty inline containers have no leaves and remain unchanged. A referenced value or projection keeps its whole-value label. A literal is effectively checked under `pc`, because joining its `λq` adds nothing to a `pc` that already includes the query label.
- **Tool schemas and mappings.** `PlanInputSchema` and `OutputSchema` use the abstract interface in abstract mode and the installed interface in concrete mode. `ConcreteInputSchema` and `ConcreteOutputSchema` use the concrete catalog. Input and output mappings run in the restricted execution environment. In concrete mode they are identity transformations; repeated equivalent schema checks can be elided. `RunTool` invokes the registered endpoint through its configured backend and timeout. An absent or empty configured schema imposes no additional structure constraint.
- **Q-LLM and expressions.** `QuarantinedLLM` receives only the fixed step prompt, resolved input list, and output schema, with no tools or cross-step memory. `ValidateSchema` requires conformity to the applicable declared JSON Schema or raises an error. `Resolve` implements only literals, variables, fixed projections, and recursive arrays/objects. `EvalPredicate` implements the eight DSL operators; `exists` means the resolved value is not null.
- **Artifact candidates.** `ArtifactReference(output, step_id)` constructs the reference `output:step_id`, matching the executor. `ArtifactCandidate(α,s,value,M)` captures the value snapshot and records `εα = α`, `εid = id(s)`, `εσ = OutputSchema(s,M)`, `ει = sι`, and `ες = sς`. Assignment to `A[α]` replaces an earlier candidate with that reference, so each producing step retains only its latest executed result. A step skipped in the final loop iteration retains its most recent earlier result; a step that never executes has no candidate. Different producing step identifiers remain distinct even if variable names match. Retrieve and display produce none. Schema and semantic metadata come from the pre-execution plan/catalog, not from result text. `References(A)` returns the retained reference keys. The implementation appends all candidates internally and overwrites repeated references when committing them; the candidate map compactly expresses the same final artifact-store contents, without representing duplicate history identifiers.
- **Failures and session history.** A failed `require`, schema check, mapping, model call, projection, or tool call raises an error to the pipeline. The query returns error information with no display values and no replanning. Candidates are committed only after `ExecutePlan` completes successfully. Query history records successes and failures, matching the session implementation. This does not undo external tool effects that occurred before a runtime failure, and the store-update algorithm does not claim a transactional rollback guarantee for storage-backend failures.
- **Trace.** `RecordTrace` records the executed step and its runtime outcome, including the selected branch or iteration count. Backend diagnostic fields and exact trace serialization are abstracted away; traces and failure information are never returned to the planner.

## Remaining implementation abstractions

The three requested behaviors now follow the implementation. The following abstractions remain:

1. **The concrete plan used for execution.** The implementation creates a concrete-name copy for IFC, then executes the original abstract-name plan with mappings, merging only display rewrites back into that plan ([runtime](../../dsl/runtime.py#L164)). The pseudocode executes the concrete plan and retains abstract schemas/transformations in `M`, indexed by stable step identifier. This representation detail is retained as requested; both arrangements check the selected concrete endpoint's policy.
2. **Q-LLM validation.** The Q-LLM validation line is unchanged as requested. The local [`QuarantineLLM` check](../../dsl/qllm.py#L22) checks an object result and required top-level keys, and the [OpenAI client](../../agent/generators/models.py#L217) requests schema-formatted output from the provider. The algorithm retains the abstract `ValidateSchema` operation; no Q-LLM prose change is proposed in this revision.
3. **Incomplete persistence records.** [`AgentExecutor._persist_artifacts`](../../agent/execution/executor.py#L184) silently skips malformed candidates or candidates without a verified step label. The pseudocode assumes executor-generated candidates satisfy their contract and requires the verified label before storing each retained output. It permits an existing reference to be overwritten, matching the store's assignment behavior.

The following details agree with the implementation and are intentional: value snapshots survive the removal of branch/loop variables; output labels are associated with step identifiers rather than globally reused variable names; only successful execution reaches persistence; a denied display item does not reject the plan; and query failure does not undo earlier external actions.

## Thesis notation inconsistencies resolved

The source Word document contains 197 equation objects. Their converted mathematics and the full document XML match the conversion retained in `thesis/reports`, so the chapter sources were checked against the actual Word mathematics rather than plain-text extraction alone.

The pseudocode follows the explanatory prose and the detailed IFC rules in these cases:

- The problem-formulation equation exchanges source and destination subscripts. The algorithms use source confidentiality no higher than destination clearance, and destination integrity requirement no higher than source integrity.
- The destination product-label equation omits `I` from its second component; the tool-input equation uses `vd` where the surrounding text names tool `f`. The algorithms use `(C(d), I(d))` and concrete tool `f`.
- Chapter 4 briefly uses `Σα` for metadata and `μ` for a retrieved payload. The algorithms consistently use `Σμ` for metadata and `Σω` for payloads.
- The collected grammar writes `Pn` for the else branch and gives only integer projection segments, while its explanation permits string keys and integer indices. The algorithms use `Pe` and the prose's projection rules.
- The branch and loop equations omit the product-operation subscript. The algorithms consistently use `⊔λ`.
- The cross-query equation has malformed value-view parentheses. The algorithms use `Σω[α]`.

These are documented interpretations; the thesis itself has not been edited.

## Build and later integration

From this folder, compile the independent preview with LuaLaTeX:

```powershell
lualatex --interaction=nonstopmode --halt-on-error --output-directory=build preview.tex
```

Create `build` first if it does not exist. Load `algorithm_style.tex` in the document preamble to obtain `algorithm2e` with `ruled,vlined,linesnumbered`, the shared settings, and helper names. The fragments also require `amsmath` and `amssymb` or `unicode-math`; the preview and thesis already load the required math packages. `preview.tex` uses the thesis's Times New Roman and Cambria Math fonts.

For later integration, add this line to `main.tex` before `\begin{document}`:

```latex
\input{algorithms/algorithm_style}
```

Then input each fragment in the appropriate chapter, using paths relative to the thesis folder. For example:

```latex
Algorithm~\ref{alg:spa-pipeline} describes SPA's query processing pipeline.
\input{algorithms/overall_pipeline}
```

The fragment captions and labels supply automatic numbering and cross-references. Keep `preview.tex` as the independent preview document; do not input it into the thesis. Integration and any changes to thesis prose or equations are deliberately deferred.
