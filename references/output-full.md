# Full output

Retain the detailed systemic format, with functional impact as well as the
theoretical diagnosis. Translate headings and prose into the report's language;
honesty labels and severities remain the shared fixed keywords.

```markdown
# Systemic analysis — <scope>

## Executive summary
<3-6 sentences: what was modeled, findings per severity, the most serious one.
For a re-audit, also state new / persisting / resolved / not verified counts.>

## Systems identified
| System | Objective | Elements | Operators |

## Conceptual machines
<Per machine: a mermaid stateDiagram-v2 (declared + built; mark hole
transitions) and, when it has <=8 states, the state x operator matrix.>

## Findings
<Ordered by severity. Each one:>
### [SEVERITY] [LABEL] Short title
- **Check**: <which of the 12>
- **Evidence**: <relative file:line or document section + a short quote>
- **Systemic diagnosis**: <in GST vocabulary: which property is violated>
- **Impact and confidence**: <functional consequence; demonstrated effect,
  conditions and impact not verified; confidence high/medium/low with its basis>
- **Executable evidence**: <level: textual | model-checked (k) | reproduced |
  proved (unbounded). Model counterexample as a step sequence with the bound;
  reproducer status, its absolute scratch path and command, and the failing
  assertion's message; conformance status;
  fix check status; Lean result (proved on the model / rejected / not
  attempted: Lean not available). When a level was not reached, the reason
  (not executable: <why>)>
- **Recommendation**: <concrete action>

<When reproduced, follow the finding with the reproducer, so it can be rerun:>
<details><summary>Reproducer</summary>

```python
<the test file as run>
```

Output: `<the failing assertion's message>`
</details>

<For a re-audit, include the resolved and not-verified antecedent tables
defined in SKILL.md, even if one is empty.>

<When seriously considered candidates were rejected, include a compact table:
candidate + evidence that refuted it. Omit when none were seriously considered.>

## Verification artifacts
| Finding | Evidence level | Model check | Reproducer | Conformance | Fix check | Proof |

<One row per finding. Then, per model file: machine, bound `k`, explored
states, invariants with verdicts, and the declared-vs-built discrepancies
with their triage (wrong intent / INCONSISTENCY / AMBIGUITY).>

## Missing pieces
<Supported architectural recommendations; omit speculative recommendations.>

## Limits and not-verified
<A coverage table with all 12 checks, none silently skipped:>
| # | Check | Verdict | Model check | Evidence / why |

<Verdict: findings (identify them), clean (what was verified), or not verifiable
(missing material). Model check: violated (k), holds up to k, not modeled, or
not formalizable. Never blur clean and not verifiable. Then describe declared
and implicit limits.>
```
