# Prose updates for the revised algorithms

The pseudocode now places full DSL validation after abstract mapping, retains the latest executed result for each producing step, and recursively redacts the leaves of inline display lists and objects. The thesis itself has not been edited.

Each passage below has three alternative replacements. Option 1 is the recommended concise version; Option 2 adds explanation; Option 3 uses more formal implementation terminology. Choose one option for each passage. File links point to the current, unchanged LaTeX source lines. The quoted wording also identifies the corresponding passage in Word, where line numbers depend on layout.

Two distinctions should remain explicit throughout the prose:

- Parsing and assignment of step identifiers occur before mapping. Full validation of scope, predicates, required fields, and annotations occurs after mapping.
- Persistence retains the latest **executed result of each producing step**, not all variables from the final loop iteration. A step skipped in that iteration can retain a result from an earlier iteration. Loop-local bindings still do not escape into the enclosing variable environment. Earlier outputs may also remain in the trace or display buffer.

No changes are proposed to the concrete-plan representation or Q-LLM validation wording, as requested.

## 1 Validation after mapping

### 1A System Design opening paragraph

Location: [system_design.tex:4](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:4).

Replace this sentence:

> SPA validates the syntax, binds abstract tools if abstract-mode is enabled, verifies its information flows, and executes the plan without returning results to the planner.

**Option 1 — recommended**

SPA parses the plan, maps abstract tools when abstract mode is enabled, validates the DSL, verifies its information flows, and executes the accepted plan without returning results to the planner.

**Option 2 — explanatory**

SPA first parses the generated plan. In abstract mode, it then maps the required capabilities to installed tools. Full DSL validation and information-flow verification follow, and only an accepted plan executes without returning results to the planner.

**Option 3 — formal**

Query processing proceeds through plan parsing, optional abstract-to-concrete tool mapping, DSL validation, information-flow verification, and execution. Execution results remain outside the planner's context.

### 1B Overall System Architecture

Location: [system_design.tex:22](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:22).

Replace the first three sentences, beginning “The plan is checked for adherence…” and ending “Then the plan is checked for compliance with the tool and display policies.” Preserve the final sentence about the deterministic executor.

**Option 1 — recommended**

The generated plan is first parsed. If it uses abstract tools, a mapping stage associates them with installed tools and creates the required input and output transformations. The plan is then checked for adherence to the DSL specification, including variable scoping, before information-flow verification checks the selected concrete endpoints and display expressions.

**Option 2 — explanatory**

Parsing establishes the plan structure and assigns step identifiers before any abstract mapping occurs. In abstract mode, the mapper then selects installed implementations and creates transformations between the abstract and concrete interfaces. Full DSL validation follows mapping, and the IFC verifier subsequently checks tool flows and rewrites prohibited display values.

**Option 3 — formal**

SPA parses the plan and, when required, establishes abstract-to-concrete bindings. After mapping, the DSL validator checks required fields, annotations, predicates, and variable scope. IFC verification then analyzes the concrete tool endpoints and the user-visible display channel.

### 1C End-to-End Query Processing Pipeline

Location: [system_design.tex:50](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:50).

Replace the entire paragraph. Its current first sentence is “The DSL validator checks that the response parses as a valid plan and that each step obeys the DSL rules,” and its final sentence places mapping after those checks.

**Option 1 — recommended**

The planner's response is first parsed into a plan, with basic structure and supported step forms checked during parsing. In abstract mode, mapping then associates every abstract tool used by the plan with an installed implementation. Full DSL validation follows mapping and checks required fields, annotations, predicates, variable references, artifact-reference placement, and scope.

**Option 2 — explanatory**

Parsing rejects a response that cannot be represented as a supported DSL plan and assigns identifiers to its steps. If abstract planning is enabled, the mapper next binds the required abstract capabilities to installed tools. Only after those bindings are established does the DSL validator perform the remaining structural and scope checks. A parsing, mapping, or validation failure terminates the query without replanning.

**Option 3 — formal**

The response passes through parsing, optional abstract mapping, and full DSL validation, in that order. Parsing constructs the plan representation and step identifiers. Mapping resolves the abstract capabilities used by the plan, while validation checks required fields, intent and output-semantics annotations, predicate structure, defined variables, legal artifact-reference placement, and scope constraints.

### 1D Scope and Well-Formedness

Location: [domain_specific_planning_language.tex:67](/C:/agents/secure-persistent-agent/thesis/chapters/domain_specific_planning_language.tex:67).

Replace only the final sentence:

> It assigns each step a unique identifier for verification and execution.

This clarification keeps the prose consistent with identifiers already being available to the mapping stage.

**Option 1 — recommended**

Parsing assigns each step a unique identifier, which is preserved through mapping, validation, verification, and execution.

**Option 2 — explanatory**

Each step receives a unique identifier during parsing, before abstract mapping; subsequent checks and execution retain that identifier to associate outputs with their producing steps.

**Option 3 — formal**

The parser establishes unique step identifiers before mapping, and later stages preserve their correspondence with the written plan steps.

## 2 Latest executed output retained for each producing step

### 2A Introduction overview of persistence

Location: [introduction.tex:44](/C:/agents/secure-persistent-agent/thesis/chapters/introduction.tex:44).

Replace only the sentence beginning “The persistence layer records artifacts for each tool call and Q-LLM invocation…”.

**Option 1 — recommended**

After successful query execution, the persistence layer retains the latest result of each executed tool or Q-LLM step as an artifact containing its payload, IFC label, and planner-visible metadata in session storage.

**Option 2 — explanatory**

After a query completes successfully, the persistence layer saves the latest executed result for each tool or Q-LLM step, together with its security label and planner-visible metadata. Repeated executions of the same step in a loop share a reference, so later results replace earlier ones.

**Option 3 — formal**

Session persistence retains one artifact per executed producing-step reference after successful execution. Each artifact contains the step's most recently produced payload, verified product label, and planner-visible metadata.

### 2B Overall System Architecture description of artifacts

Location: [system_design.tex:24](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:24).

Replace only this sentence:

> Every tool and Q-LLM output is stored in the artifact store as a persistent artifact ε.

**Option 1 — recommended**

After successful execution, the latest output of each executed tool or Q-LLM step is retained in the artifact store as a persistent artifact ε.

**Option 2 — explanatory**

Each executed tool or Q-LLM step contributes a persistent artifact ε after successful query execution. Repeated executions of that step use the same reference, so the store retains its latest output.

**Option 3 — formal**

For each producing step that executes, the artifact store retains its most recent output under a reference derived from the output variable and step identifier, provided the query completes successfully.

### 2C Persistent State and Cross-Query Reuse

Location: [system_design.tex:79](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:79).

Replace the second sentence, “When a tool or Q-LLM step produces a value eligible for persistence, SPA creates a fresh artifact reference,” with one option below. The surrounding sentences about the three store views can remain.

**Option 1 — recommended**

A tool or Q-LLM output uses an artifact reference derived from its output variable and step identifier. Repeated executions of the same step share that reference, so successful execution retains only the latest produced value for that step.

**Option 2 — explanatory**

SPA constructs a producing step's artifact reference from its output variable and step identifier. A loop reuses that reference when it executes the same step again, causing later results to replace earlier results in persistence. If a step is skipped in the final iteration, its latest result from an earlier iteration remains the one retained.

**Option 3 — formal**

The artifact reference identifies a producing step rather than an individual loop occurrence. Outputs from repeated occurrences are committed under the same reference, and the last executed occurrence determines the retained payload. Steps that never execute create no artifact.

### 2D Plan Execution description of artifact candidates

Location: [domain_specific_planning_language.tex:78](/C:/agents/secure-persistent-agent/thesis/chapters/domain_specific_planning_language.tex:78).

Replace the entire paragraph beginning “For each executed tool or q-llm step…”. Its present wording can suggest that every iteration produces a separately retained artifact and that persistence reads the final variable environment.

**Option 1 — recommended**

For each executed tool or q-llm step, the interpreter captures the output value and records its artifact reference, output schema, intent, and output-semantics annotations. The reference is derived from the output variable and step identifier. After successful execution, the agent stores the latest captured value for each reference with its verified label and metadata. Loop-local bindings remain local, and repeated executions of a step do not produce separately retained artifacts.

**Option 2 — explanatory**

Each executed tool or q-llm step produces an artifact candidate containing a snapshot of its result and the associated schema and planner-authored annotations. Repeated executions of the same step share an artifact reference, so committing the candidates after successful execution leaves the latest result under that reference. A step skipped in the last iteration retains its most recent earlier result. Capturing values when they are produced allows persistence to save them even after branch or loop bindings leave scope; the display buffer is maintained separately.

**Option 3 — formal**

The interpreter associates each tool or q-llm result snapshot with the producing step's output variable and identifier, which determine its artifact reference. Persistence commits results only after successful plan execution and retains the last produced snapshot for each reference, together with the verified step-output label and planner-authored metadata. This storage rule is independent of the lifetime of local variable bindings and does not remove earlier values from the display buffer or execution trace.

## 3 Recursive display redaction

### 3A Display Step Redaction

Location: [information_flow_model.tex:179](/C:/agents/secure-persistent-agent/thesis/chapters/information_flow_model.tex:179).

Replace the three sentences starting “Each item provided to the display step is checked…” and ending “SPA replaces the offending item with a redaction marker and renders the remaining permitted items.” Preserve the surrounding explanation of the display channel and its policy.

**Option 1 — recommended**

The verifier recursively checks literals and references within inline display lists and objects against the display policy. It replaces prohibited values with redaction markers while preserving permitted values and the surrounding container structure. References to stored values and field projections are checked using their whole-value labels. A failed display check causes redaction rather than rejection of the plan.

**Option 2 — explanatory**

For display expressions, the verifier descends through inline lists and objects and checks each literal, variable reference, or projection under the current program-counter label. A prohibited leaf is replaced with a redaction marker, while permitted leaves remain visible. For example, an inline object can retain a public heading while its confidential content reference is redacted. A referenced runtime object is checked as one labeled value, and selecting one of its fields does not remove the source object's restrictions. Display failures do not reject the plan.

**Option 3 — formal**

Display verification traverses the syntactic expression tree, treating inline lists and ordinary objects as containers and literals, variable references, and projection references as leaves. Each leaf is checked under its effective label, including the program-counter label, against the display policy. A failing leaf is replaced with a redaction marker without rejecting the plan or removing permitted sibling expressions. Referenced runtime values are not traversed for finer labels; their projections retain the source value's product label.

### 3B Plan Execution description of display

Location: [domain_specific_planning_language.tex:80](/C:/agents/secure-persistent-agent/thesis/chapters/domain_specific_planning_language.tex:80).

Replace only this sentence:

> Prior to execution, the verifier replaced items prohibited by the display policy with redaction markers.

**Option 1 — recommended**

Before execution, the verifier recursively replaces prohibited literals and references within inline display lists and objects with redaction markers.

**Option 2 — explanatory**

The verifier has already rewritten prohibited leaves of inline display lists and objects as redaction markers, so the executor resolves the permitted expressions and markers in their original container structure.

**Option 3 — formal**

Execution evaluates the display expressions after static redaction has replaced every prohibited expression leaf while preserving permitted siblings, list order, and object keys.

### 3C End-to-End Query Processing Pipeline description of redaction

Location: [system_design.tex:52](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:52).

Replace only the final sentence:

> Display items that fail the display policy are marked for redaction.

**Option 1 — recommended**

Prohibited leaves of inline display lists and objects are replaced with redaction markers, while permitted values remain available for display.

**Option 2 — explanatory**

Display expressions are checked recursively: prohibited literals and references are redacted, permitted siblings are preserved, and references to stored values retain their whole-value labels.

**Option 3 — formal**

The verifier rewrites failing display-expression leaves under the display policy without rejecting the plan or changing the labels of referenced values.

## Other passages

The following passages do not need substantive changes once the detailed descriptions above are revised:

- [system_design.tex:63](/C:/agents/secure-persistent-agent/thesis/chapters/system_design.tex:63) already places IFC verification after mapping.
- [domain_specific_planning_language.tex:42](/C:/agents/secure-persistent-agent/thesis/chapters/domain_specific_planning_language.tex:42) correctly keeps iteration bindings local. Do not change it to suggest that final-iteration variables escape the loop.
- [domain_specific_planning_language.tex:93](/C:/agents/secure-persistent-agent/thesis/chapters/domain_specific_planning_language.tex:93) correctly describes whole-value labels. Recursive redaction of inline syntax does not introduce field-level labels for stored objects.
- [information_flow_model.tex:181](/C:/agents/secure-persistent-agent/thesis/chapters/information_flow_model.tex:181) correctly includes control dependence in redaction. This applies to literals and references inside inline containers as well.
- The brief references to redacted “display items” in the introduction, conclusion, and verification summary can remain as summaries. The detailed IFC section should define the recursive granularity explicitly.

The retained concrete-plan representation and Q-LLM validation operation require no changes for this revision.
