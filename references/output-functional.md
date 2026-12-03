# Functional output (default)

This format presents the same verified findings as `full` for practical
decision-making. Describe the failed behavior, its trigger and its consequence
without GST terminology, check numbers, diagrams, state matrices, inventories
or theoretical architecture explanations. Concise does not mean incomplete:
retain independent findings, severity, honesty labels, evidence, conditions,
confidence and unverified antecedents.

Use this structure, translating headings and prose into the report's language:

```markdown
# Functional findings — <scope>

## Summary
<What was reviewed, findings per severity, and the most consequential effect.
For re-audits: new / persisting / resolved / not verified counts, including zeros.>

## Findings
<Order by severity. For each finding:>
### [SEVERITY] [LABEL] <Title describing a functional consequence>
- **What happens and when**: <expected behavior versus actual behavior;
  concrete trigger or plausible condition, without inventing incidence>
- **Functional impact**: <who or what is affected, blocked or incorrect;
  separate demonstrated consequences from conditional or unverified effects>
- **Evidence and confidence**: <relative file:line or document section;
  concise observation/trace; confidence high/medium/low with its basis>
- **How it was confirmed**: <in plain words, the strongest confirmation
  obtained and what it covers; see the phrasings below>
- **Recommended action**: <concrete correction or business decision;
  for AMBIGUITY, state the question that determines the correct behavior;
  say whether the correction was tried on a copy and removed the problem>

<When reproduced, follow the finding with:>
<details><summary>How to reproduce it</summary>

`<command>`

```python
<the test file as run>
```

Result today: `<the failing assertion's message>`
</details>

<For re-audits: resolved and not-verified antecedent tables with the shared
evidence requirements. Describe the changes and missing verification in
functional language; do not copy an old theoretical diagnosis.>

## Scope and pending verification
<Scope actually reviewed; functional behavior that could not be verified;
material missing evidence; deliberate product limits relevant to a decision.
No twelve-check coverage table or theoretical limits discussion.>
```

Phrase the confirmation by what was done, never by method names (no "Lean",
"model checking", "bound", "conformance", "reproducer level"):

- reproduced: "We reproduced it by running the code: a payment that fails
  and is retried after the invoice is issued stays unapplied."
- model-checked: "We reviewed every combination of up to 6 events —
  duplicated, out of order or retried — and this sequence breaks it:
  <steps in plain words>. We did not run the code itself."
- proved: "With the proposed correction, the result is mathematically
  guaranteed to be the same for any order and any number of redeliveries"
  — and, when the code could not be run against that description, add that
  the guarantee covers the described behavior, not the running code.
- not executable: "Not confirmed by running it: it depends on <the external
  refund service / a database / only the design document>."
- correction tried: "Applying the correction to a copy made the problem
  disappear."

If there are no verified findings, say so, identify the behavior checked and
keep the pending-verification section. Never invent findings or a
recommendation merely to fill the template. Do not include a `full` appendix,
theoretical explanation or methodology recap unless the user changes the mode.

For example, describe a failed retry as: "A payment that fails on its first
delivery remains unapplied even when the same payment is retried after the
invoice is issued." The consequence is an unpaid invoice despite the retry;
it is not evidence by itself of external monetary loss or production frequency.
