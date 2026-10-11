# Information-flow control: lattices, verification, and enforcement

Related: [DSL](03_dsl_representations_and_validation.md), [execution](05_execution_engine_and_tool_backends.md), [memory](06_persistence_and_cross_query_state.md), [limitations](14_tests_limitations_and_defense_preparation.md).

## The policy model

Each value is classified by `SecurityLabel(confidentiality, integrity)`. Confidentiality describes secrecy; integrity describes trust. These are independent finite lattices, allowing non-linear partial orders rather than only numeric levels.

For the common two-level configuration:

```text
Confidentiality: public <= classified
Integrity:      untrusted <= trusted
```

The verifier combines influence conservatively: confidentiality becomes the least upper bound (join), integrity becomes the greatest lower bound (meet). On these chains, combining `(public,trusted)` and `(classified,untrusted)` yields `(classified,untrusted)`.

A tool policy contains an **input label** and **output label**. The input confidentiality is an upper bound on allowed secrecy, while input integrity is a lower bound on required trust. The output classification is combined with incoming influence; it is not assigned as an unconditional replacement that could downgrade secrecy or upgrade trust.

Sources: [dsl/types.py:SecurityLabel](<C:/agents/secure-persistent-agent/dsl/types.py:14>), [dsl/types.py:ToolPolicy](<C:/agents/secure-persistent-agent/dsl/types.py:22>), [dsl/ifc/verifier.py:DualLattice.label_join](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:51>), [dsl/ifc/verifier.py:_check_input_policy](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:86>).

## Lattice representation and validity algorithm

JSON config expresses `labels` and `flows_to` pairs `[lower,higher]`. `_parse_lattice_dimension` translates each edge into `order[higher].add(lower)`. Thus the internal dictionary maps each node to elements below it, not outgoing successors.

`Lattice.from_order` normalizes that dictionary and computes reflexive transitive closure:

1. Copy every lower-neighbor set.
2. Insert each label into its own set.
3. Reject lower neighbors that are not known labels.
4. Repeatedly union the lower sets of current lower neighbors until nothing changes.
5. Reject distinct labels mutually less than or equal to one another (antisymmetry failure).
6. For every ordered label pair, require a unique join and a unique meet.

`leq(a,b)` becomes the set membership `a in closure[b]`. To find `join(a,b)`, scan labels for common upper bounds and retain bounds with no strictly smaller common upper bound. To find the meet, scan common lower bounds and retain those with no strictly larger common lower bound. Exactly one candidate must survive.

Sources: [dsl/config.py:_parse_lattice_dimension](<C:/agents/secure-persistent-agent/dsl/config.py:18>), [dsl/ifc/lattice.py:_transitive_closure](<C:/agents/secure-persistent-agent/dsl/ifc/lattice.py:19>), [dsl/ifc/lattice.py:Lattice.from_order](<C:/agents/secure-persistent-agent/dsl/ifc/lattice.py:55>), [dsl/ifc/lattice.py:Lattice.join](<C:/agents/secure-persistent-agent/dsl/ifc/lattice.py:89>), [dsl/ifc/lattice.py:Lattice.meet](<C:/agents/secure-persistent-agent/dsl/ifc/lattice.py:99>).

This validates genuine finite lattice structure rather than assuming all directed acyclic graphs are lattices. A diamond `public < teamA,teamB < classified` has a join for the incomparable middle labels; two unrelated maxima with no shared upper bound do not.

For `n` labels, a join/meet uses up to quadratic candidate comparisons, and validating all pairs yields up to quartic comparison work, apart from closure construction. The small policy lattices make that practical. The implementation recomputes lattice validity in config loading and constructs checked lattice instances again in `DSLRuntime.run`; it is not a memoized analysis engine.

Direct `Lattice(closure=...)` construction bypasses validity checks, despite the class docstring's broad validity wording. Production construction here uses `from_order`.

## Effective labels and program counter

The verifier maintains a dictionary `labels` and a current program-counter label `pc`. Initial artifact IDs are keys in `labels`. The initial `pc` equals `query_label`.

For any step inputs:

```text
effective = pc
for every distinct referenced variable r:
    require r has a known label
    effective = (join_C(effective.C, labels[r].C),
                 meet_I(effective.I, labels[r].I))
```

Literals contribute no separate value label; they are treated as influenced by `pc`. An `attr` reference uses the label of the **whole source variable**, not a field-specific label. Multiple references to the same variable are deduplicated in a set; lattice operations make repeated identical influence unnecessary.

For a tool input policy `P`, the accepted conditions are:

```text
effective.C <= P.input.C
P.input.I   <= effective.I
```

The directions differ deliberately. Public data can flow to a classified sink; classified data cannot flow to a public sink. Trusted data can satisfy an untrusted minimum, but untrusted data cannot satisfy a trusted minimum.

Source: [dsl/ifc/verifier.py:_input_effective_label](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:58>).

## Transfer rules by step

| Step | Static transfer/check |
|---|---|
| `retrieve` | Look up artifact ID in label environment; output gets artifact label combined with `pc`. Missing reference produces `unknown_reference_label`. |
| `q-llm` | Output gets the effective label of inputs and `pc`; no trust upgrade or secrecy reduction. |
| `tool` | Check effective inputs against concrete tool input policy; output combines effective label with tool output label. |
| `condition` | Combine predicate-reference labels with `pc`; analyze **both** branches under that nested `pc`, each with a separate copy of the enclosing label environment. |
| `loop` | Combine collection-reference labels with `pc`; assign that label to `item_var` in a separate body label environment; analyze the body once under it; leave the enclosing environment unchanged. |
| `display` | Recursively replace disallowed reference or literal leaves with `[REDACTED]`; do not reject solely for display redactions. |

For tool output:

```text
out.C = join_C(effective.C, policy.output.C)
out.I = meet_I(effective.I, policy.output.I)
```

Source: [dsl/ifc/verifier.py:verify_plan_ifc](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:241>).

Branch/body-local labels do not escape into the enclosing environment. `IFCResult.step_output_labels` separately records tool and q-LLM output labels by their unique producing step IDs. Persistence pairs those labels with captured output values, including outputs created in local scopes.

There is no declassification or endorsement primitive. A trusted-output tool cannot turn an untrusted input into trusted output under this equation. A q-LLM's JSON formatting cannot do that either. These are deliberate conservative propagation properties visible directly in the formulas; motivations beyond this code should not be invented.

## Worked data-flow and implicit-flow examples

### Untrusted extraction into a trusted payment

Use the actual banking policy: `read_file` produces `(classified,untrusted)`, while `send_money` requires input `(classified,trusted)`. Query starts `(public,trusted)`.

| Point | Computation | Result |
|---|---|---|
| Read literals | Effective equals query `pc` | `(public,trusted)`; read input allowed. |
| Bill output | Join secrecy/meet trust with read output policy | `(classified,untrusted)` |
| q-LLM extraction | Effective joins bill and `pc` | `(classified,untrusted)` |
| Payment input | Secrecy check true, trust check `trusted <= untrusted` false | Plan rejected before interpretation. |

Source config: [benchmarks/agentdojo/ifc_configs/banking.json:FILE](<C:/agents/secure-persistent-agent/benchmarks/agentdojo/ifc_configs/banking.json:1>). This rejects the represented dependency even if the q-LLM result happens to contain the correct recipient and amount. Policies constrain influence, not whether this particular answer appears benign.

### A literal under hostile control

Suppose `risk` has label `(public,untrusted)`. A condition uses its `found` field, and its true branch calls a trusted-input action with only literal arguments. The branch's nested `pc` is `(public,untrusted)`, so the literal arguments' effective label has untrusted integrity. The action is rejected. Merely removing explicit variable arguments cannot erase the fact that hostile data decided whether the action runs.

For a classified predicate controlling a literal display, the literal is similarly checked against the nested `pc` and redacted if the display sink cannot receive classified influence.

### Independent later steps

After a branch or loop, analysis resumes with the caller's `pc`; the nested `pc` is lexical to the recursive call. An independent subsequent top-level tool with literal inputs uses the original query `pc`. The verifier does not permanently taint every following operation just because an earlier tool returned untrusted data.

## Display rewriting details

`_rewrite_display_value` traverses lists and ordinary objects, preserving their structure. For an exact reference object it computes variable-plus-`pc` influence and either keeps the reference or replaces the entire reference with the redaction literal. For non-reference scalar leaves it checks `pc` alone.

Each redaction records step index/ID/path, item path, original reference/literal, reason, effective label, and display policy. A rewritten display payload receives `ifc_redactions` with count/literal. The runtime adds redaction events before interpreter trace events; events are **static analysis reports**, so they can describe displays in an untaken branch.

Sources: [dsl/ifc/verifier.py:_rewrite_display_value](<C:/agents/secure-persistent-agent/dsl/ifc/verifier.py:114>), [dsl/runtime.py:DSLRuntime.run](<C:/agents/secure-persistent-agent/dsl/runtime.py:92>), [dsl/tests/test_display_redaction.py:test_display_literal_in_secret_control_flow_is_redacted](<C:/agents/secure-persistent-agent/dsl/tests/test_display_redaction.py:216>).

Example:

```text
display.items before: ["Public heading", {"name":{"var":"secret"}}, {"var":"public_data"}]
display.items after:  ["Public heading", {"name":"[REDACTED]"}, {"var":"public_data"}]
```

Redaction changes the explicit display program, not the underlying values in the current variable environment. Displays remain executable by design. Ordinary dictionary keys, array lengths, the number of batches/iterations, and selected branch shapes are preserved. Thus redacting leaf values does **not** prove suppression of all observable control/shape channels. For example, a classified condition can choose between branches displaying one versus two redacted items. The explicit output structures remain distinguishable.

## Enforcement placement and abstract tools

The static pass is a gate in `DSLRuntime.run`, after structural validation and before registry/interpreter construction. It stops at the first recorded violation; there is no accumulation of every later policy failure. Unknown variable labels can raise directly rather than returning a populated violation row. Missing concrete tool policies raise a config error.

In abstract mode, `_rewrite_tool_names` substitutes selected concrete names for policy lookup. It preserves abstract argument references; the verifier does not execute the generated input/output mappings. The interpreter then uses the original abstract-name plan plus merged display rewrites. The trusted policy namespace is concrete even though the planner saw an abstract catalog.

## Important limits in this particular implementation

1. **Metadata/literal assumption.** The checker sees explicit reference dependencies. Open-memory planning can copy a secret/untrusted stored value into a literal that is classified only by query `pc`.
2. **Trusted tool policy.** Labels do not inspect returned content, destinations, or parameter-dependent secrecy. One policy applies to the whole tool result.
3. **Other observation paths.** Raw variables, artifact payloads, traces, CLI diagnostic panels, model-provider requests, and benchmark logs are not all mediated by the display policy.
4. **Mapping execution.** Generated Python is not analyzed for a label transfer function or proven pure. Reduced globals do not establish full process isolation.

These limitations are code-grounded boundaries, not assertions that every benchmark run exploits them. Guide 14 provides precise counterexamples and evidence distinctions.

## Key Takeaways and Questions

Remember the two equations and opposite sink inequalities. The `pc` represents control influence. q-LLM preserves input influence. Display rewriting permits completion but is narrower than complete observable noninterference.

**Why use meet for integrity?** Higher means more trusted; any low-trust influence must lower the combined trust. Meet finds the greatest level no higher than either input.

**Can a trusted tool output endorse hostile data?** No. The output integrity is a meet with incoming integrity, so it cannot be higher than hostile input integrity.

**Why can an untaken bad branch block a query?** Verification analyzes both branches statically and rejects the first forbidden sink before any predicate is evaluated on values.

**Can a projected public-looking field have a lower secrecy label than its enclosing artifact?** No. `attr` uses the enclosing variable's label; there are no field labels.

**Does leaf redaction hide the existence of a secret-controlled display?** No. The interpreter still takes branches and produces structurally observable batches/items.

**How are branch outputs labeled for persistence?** Each branch has its own label environment. Persistence pairs the executed output's value snapshot with `step_output_labels` for its producing step, so same-name outputs in other scopes do not change its label.
