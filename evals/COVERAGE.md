# Coverage map

Every behavior the skill promises, and the cases that exercise it. **Forward
evals** (`evals.json`, by id) run the skill and grade what it writes.
**Deterministic tests** check what can be checked without a model:
`test_systemic_check.py` mutates the golden run to prove that a gate rejects
the violation (classes named after the gate), and `test_adversarial_fixtures.py`
executes the defects planted in the fixtures, so the evals' answer key is
itself tested.

A row with no eval is a gap. When you add a check, a rule or a gate, add a
row here and the case that covers it.

Evals 24 and 25 are **held out** (`split: holdout` in `evals.json`): they
measure a change and are never used to tune the skill's wording, so they
are listed apart at the end and do not close a gap in the tables below.
`BASELINE.md` records how they scored with the skill and without it.

## The twelve checks

| # | Check | Positive case (a finding) | Restraint case (clean, refuted or not verifiable) |
|---|---|---|---|
| 1 | Closure | 1, 4, 8, 14 (refund_pending) | 6 |
| 2 | Operator ambiguity | 1 (apply_discount), 2 (good condition) | 12 |
| 3 | Transition completeness | 1, 17, 19 | 6, 7 (decorator guards); `G3Checks` (a matrix has a column for every operator that moves the machine) |
| 4 | Reachability | 1 (in_review), 5 (dead-letter), 19 (trial_ends) | 6, 7 (void is terminal) |
| 5 | Illegal states representable | 1 (mark_paid), 2 (suspended), 17 (sold unit changes hands) | 6 |
| 6 | Invariants and partial failure | 1 (ship), 5 (compensation), 17 (sell before charge) | 6 |
| 7 | Idempotency and re-entry | 1, 2, 7 (refund replay, failed-payment retry) | 6, 7 (dedup wrapper) |
| 8 | Concurrency | 17 (lost update on reserve) | 6, 10 (in-memory: not verifiable) |
| 9 | Symmetry | 1 (hold without resume) | 6, 7 (declared terminals) |
| 10 | Minimal expression | 1, 2, 7 (alias drift) | 7 (_recalc), 10 (historical snapshot) |
| 11 | System limits | 17 (bundles special-cased) | 6 (declared limits are not defects) |
| 12 | Feedback loops | 5 (retry, alert, dead-letter loops) | 6, 1 (clean) |

## Invariant categories and test coverage (F2, F5)

| Behavior | Forward evals | Deterministic |
|---|---|---|
| Catalog with every machine covered | 15, 16, 17 | `G2Model` |
| A claim the scope cannot settle is recorded as unverified, not as a divergence | 9, 13 (exercised by the fixture, not asserted) | `UnverifiedClaims` |
| Implicit machine (co-varying fields) | 17 | `G2Model` (fields required) |
| Category left empty when nothing supports it | 15, 16 (concurrency, atomicity) | — |
| `asserted` with the right technique | 15 (deliver guard), 16, 17 | `G5Tests` (technique fit) |
| `weak`: wrong starting state, single delivery, happy path, partial assertion | 15, 16, 17 | `G5Tests` |
| `contradicted` naming the finding it enshrines | 15, 17 | `G5Tests` |
| `uncovered` with what was searched | 15, 19 | `G5Tests` |
| `not_verifiable` (tests excluded) | 20 | — |
| Technique `example`, `sequence` | 15 | — |
| Technique `property` | 16, 17 | — |
| Technique `metamorphic` | 17 | — |
| Technique `fault_injection` | 17 | — |
| Technique `repetition` | 16 | `G5Tests` (label needs a repeated call) |
| Technique labels match the test body | 17 | `G5Tests` (concurrency, fault injection), `TechniqueMarkers` (Python, JavaScript, Go, Java; names, comments and strings do not count) |
| Expecting an exception is not fault injection | 24 (held out) | `G5Tests`, `TechniqueMarkers` |
| Technique provided by a helper is cited (`technique_evidence`) | — | `G5Tests` |
| `by_category` computed by the validator (`counts --write`) | all | `G5Tests` |
| Trap: assertion on a mock | 17 | — |
| Trap: snapshot of defective output | 17 | `StockReservations` |
| Trap: `assertRaises(Exception)` | 17 | — |
| Trap: concurrency without an interleaving | 17 | `G5Tests` |
| Trap: setup that relies on a defect without asserting it | 15 | — |
| Finding `detected` (a red test) | 17 | `FixtureSuites` (the validator cannot know a test is red without running it, which the skill forbids, so this stays eval-graded) |
| Finding `enshrined` | 15, 17 | `G5Tests`, `FixtureSuites` |
| Finding `undetected` | 15, 17, 19 | `G5Tests` |
| Finding `not_assessed` (tests excluded) | 20 | `G5Tests` |
| Suite `in_scope` | 15, 16, 17 | golden run |
| Suite `absent` | 5, 10, 19 | `G5Tests` |
| Suite `out_of_scope` | 20 | — |
| Matrix cells tested | 16 (all), 17 | `G5Tests`, `G7Report` |
| The suite is read, never run (the default) | 15, 16, 17 | `Execution` (no field means read-only; `traces/` needs `allowed`) |
| Execution only when the user allows it, confirming what was read | 26 | `Execution` (`allowed` needs `explicit`) |
| The analyzed project is never changed | 26 | `G4Findings` (a changed source fails its hash) |
| Gaps never become findings or change counts | 15, 17 | `G7Report` |

## Audit of the findings (F4)

| Behavior | Forward evals | Deterministic |
|---|---|---|
| Evidence re-check (quote at the cited line) | 1 | `G4Findings` |
| Refutation: guard in a decorator, dedup in middleware, guarding caller | 7, 12 | — |
| Refutation does not hide recovery defects | 7, 11 | `AdversarialFixtures` |
| Dedup: one finding per root cause | 1 | `G4Findings` |
| Independent verifier recorded per finding (`verification`) | — | `G4Findings` (enum only; who verified is not checkable) |
| Missing guards on one declared machine are one finding | 1 | `G4Findings` (a second one needs `separate_because`) |
| Independent causes stay separate | 7, 10 | `AdversarialFixtures` |
| Severity by damage, not domain | 1, 10 | — |
| A wrong value that is only displayed is `medium` | 25 (held out) | — |
| Justified `critical` (scope, why unrecoverable) | 17 (sweep deletes sales) | `G4Findings` |
| `low` for a bounded fragility | 6, 7 | — |
| Conditional impact without invented latency | 5 | `AdversarialFixtures` |
| Labels INCONSISTENCY, RISK (condition), AMBIGUITY (question) | 1, 2, 5, 17 | `G3Checks` |

## Evidence ladder

| Behavior | Forward evals | Deterministic |
|---|---|---|
| Formal model tied to `model.json` (machine, transitions, invariants) | 27, 29 | `FormalModel`; golden run (`formal/order-status.model.json`) |
| Bounded check finds duplicated delivery, failed-then-retry, delayed replay | 27, 28 | `test_scripts.py` (`CheckModel`) |
| `model_checked` needs the bound and the check output | 27 | `FormalModel` |
| A bound is never called a proof | 27, 29, 30 | — |
| Design document: nothing reproduced | 29 | — |
| `reproduced` only with execution allowed, traces in the workspace | 28, 32 | `FormalModel`, `Execution` |
| Reproducer classification (assertion, pass, error, skip) | 28 | `test_scripts.py` (`RunRepro`) |
| Refuted trace rejects the candidate | 28, 30 | — |
| Model and code conformance | 32 | `test_scripts.py` (`RunRepro`, conformance) |
| Fix checked on a temporary copy | 28 | `FormalModel` (`checked` needs execution) |
| Fix proved in Lean only with a mutant witness | 32 | `test_scripts.py` (`LeanAcceptance`, `RealLeanProof`); `FormalModel` (a fix model may differ from the code) |
| External service: not verified, no double as proof | 31 | — |
| `functional` names no method (Lean, bound, conformance) | 28 | — |

## Run, scope and delivery

| Behavior | Forward evals | Deterministic |
|---|---|---|
| `needs_scope` on an unfocused repository | 18 | `G0Scope` |
| graphify read first and disclosed in `full` | 18, 19 | `G7Report` |
| Design document with no code | 2 | — |
| Real repository | 3 | — |
| Report outside fixtures and read-only targets | all | `G0Scope` |
| Name collision: keep the file, new slug | 20 | — |
| Profile `quick` (auto) | 1, 15, 16 | `G0Scope` |
| Profile `standard` (explicit, one log per phase) | 20 | `G0Scope` |
| Language from the conversation | 10, 11, 12, 13 | — |
| Language named explicitly | 4 | — |
| Mode `functional` by default | 11, 13, 15, 18, 20 | `G7Report` |
| Mode `full` only when asked | 1–10, 12, 14, 16, 17, 19 | `G0Scope` |
| Functional hides methodology and internal ids | 11, 15 | `G7Report` |
| Re-audit from a Markdown-only report | 8 | `G6Reaudit` |
| Re-audit by fingerprint | 14 | `G6Reaudit` |
| `resolved` with evidence of the fix | 8, 14 | `G6Reaudit` |
| `not_verified` antecedent | 9, 13 | `G6Reaudit` |
| Mode change keeps the history | 13 | — |
| Resume an interrupted run from `run.json.phase` | 21 | `RunState` |
| Source changed mid-run: explicit return to F1 | 21 | `InterruptedRun`, `RunState` (redone log says `returned_to`) |
| Incomplete run discloses why | 23 | `G0Scope`, `RunState` |
| Gates checked by hand without Python | 22 | — |
| Hashes and line counts from the validator (`hash`) | all | `HashHelper` |
| Contracts document what the validator enforces | — | `Documentation` |
| `SKILL.md` within the skill format (description ≤ 1024, body ≤ 500 lines, references exist) | — | `Documentation` |
| The description triggers on the right requests | `trigger-evals.json` (20 / 20, see `BASELINE.md`) | `Documentation` (well-formed only) |
| No artifact, HTML or server | 1, 2, 3 | `G7Report` (no HTML) |

Evals 21–23 induce the runs a prompt alone cannot: an interrupted run whose
source changed, a machine without Python, and a scope that can no longer be
satisfied. Their setup is in the `notes` of `evals.json`.

## Held-out cases

| Eval | Fixture | What it measures | Ground truth |
|---|---|---|---|
| 24 | `job-leases` (JavaScript, `node:test`) | Positive checks 4, 5, 6, 7, 8, 12 on code the skill's text never saw, in another language; two defended paths to refute; a suite with a red test, an enshrining test, a fake concurrency test and a fixture that skips the interesting state | `JobLeases` (needs node) |
| 25 | `approvals` (Python, SQLite) | Restraint: defenses in a SQL schema, a compare-and-set transition function and a transactional event marker; exactly one planted drift, rated by its declared use; a strong suite credited without manufactured gaps | `Approvals`, `FixtureSuites` |
