# The 12 systemic checks — how to detect each one

Operational guide for phase F3. Every check ends as one entry in
`checks.json` with a verdict (`findings`, `clean` or `not_verifiable`), and
every suspected defect as a candidate `C-n` with quoted evidence (see
`references/run-contracts.md`). Candidates are hypotheses; F4 audits them and
groups them by root cause (`references/dedup.md`). For each check: what to
look for, how to detect it in code or documents, what the bounded check of a
formal model covers (**Model**), how to write its reproducer when execution
is allowed (**Reproduce**; both in `references/execution.md`), and how to
calibrate severity. Checks 1, 2, 10 and 11 come directly from the GST
framework; the rest are practical extensions of the same principle (system
consistency) for real software with queues, retries and concurrency.

**On the severities below**: they describe the typical case for each check,
not a ceiling. The authoritative rubric is the one in `SKILL.md` — rate by the
damage the finding actually causes. When a check's usual severity and the
rubric disagree, the rubric wins. A monetary domain or persisted value does
not by itself establish critical impact; justify that threshold with the
causal path, scale and recoverability required by the rubric.

## 1. Closure

**What**: every operation on the system's elements produces an element the
system represents.
**Detect**: list the valid values of each state field (enum, constants, CHECK
constraint, docs). Then find every write to that field (assignments, UPDATE,
`.status =`) and verify the written value belongs to the set. Also look for
operation results with no branch that handles them (a `match`/`if-elif` with
no case for a producible value).
**Model**: `closure_violations` (a transition writes a status outside
`built.states`).
**Reproduce**: call the operator from a valid state and assert the resulting
status is in the declared set; for an unhandled result, feed it to the
consumer and assert it is handled.
**Severity**: high for a demonstrated invalid business state; critical only
with evidence of the rubric's severe impact, not persistence alone.

## 2. Operator ambiguity (the `A U B` problem)

**What**: an operator with more than one reasonable interpretation.
**Detect**: parameters that change meaning based on their value or type
(`value <= 1` means fraction, otherwise amount); boolean flags that fork
semantics; the same function with different effects depending on the caller;
names that promise one thing and do another. In documents: operations
described without specifying order, side or unit.
**Model**: not formalizable; decide from the code.
**Reproduce**: call the operator with both readings' inputs (`0.5` and `5`)
and assert the documented unit; skip when the contract itself is undecided
(AMBIGUITY).
**Severity**: high if two current callers already interpret it differently;
medium if it is a latent trap.

## 3. Transition completeness (state × operator matrix)

**What**: for every (state, operator) pair the answer must be: a defined
transition, an explicit prohibition (guard with a clear error), or — the
finding — a **hole**: the operation proceeds without considering that state.
**Detect**: build the matrix (it is written to `checks.json.matrices`, one
cell per state × operator; every `hole` names its candidate or a note). The
columns are the operators that read or write the machine's fields. Look for operators that mutate state without
checking the current state (missing guard). Contrast with declared rules ("a
shipped order cannot be canceled") — a missing guard that contradicts a
declared rule is an INCONSISTENCY, not just a hole.
**Model**: the `matrix` (`unguarded:` cells) and
`declared_vs_built.built_allows_undeclared`.
**Reproduce**: put the element in the forbidden state and call the operator;
assert it is rejected and the state is unchanged.
**Severity**: high for a hole that violates business validation; elevate to
critical only when the resulting impact meets the authoritative rubric.

## 4. Reachability

**What**: states no operation produces (unreachable), non-terminal states
with no exit (absorbing), transitions no flow executes (dead).
**Detect**: for each declared state, find who writes it and who exits it. A
declared state with no writers is unreachable (or its writer lives outside
the system — note it as a limit). A non-final state without outgoing
transitions is a trap.
**Model**: `unreachable`, `absorbing_nonterminal`, `dead_transitions`.
**Reproduce**: drive the element into the absorbing state and assert an exit
exists (call every operator; none leaves). Unreachable states usually stay
textual.
**Severity**: medium (unreachable = dead component); high if real data is
trapped in an absorbing state.

## 5. Illegal states representable

**What**: the model allows persisting combinations the business forbids.
**Detect**: identify fields that co-vary with state (`paid_at` only with
`status ∈ {accepted, closed}`; `deleted_at` excludes `active=true`). Check
whether any operator can write the forbidden combination (missing guard,
partial updates) and whether the schema permits it (no constraint). The
pattern recommendation is "make illegal states unrepresentable": model so the
combination cannot exist (sum types, constraints, a single source field).
**Model**: partially: an `effect_forbidden_from` invariant, or a transition
writing a status without the co-varying field.
**Reproduce**: run the sequence that writes the forbidden combination and
assert the combination never appears.
**Severity**: high for a demonstrated forbidden combination; critical requires
severe supported consequences beyond the money/inventory domain label.

## 6. Invariants and partial failure

**What**: properties that must always hold (Σ payments = total paid;
stock ≥ 0) and what happens when the operator maintaining them fails halfway.
**Detect**: find operations with multiple writes (two tables, table +
external API, table + file) without a transaction or compensation. Ask: if it
fails after write 1 and before write 2, which invariant is broken? Who
repairs it? `TODO: transaction` comments are confessions.
The invariants themselves are catalogued in F2 (`references/invariants.md`);
a candidate that breaks one lists its `I-n` in `refs`, so F5 can check
whether the suite would have caught it.
**Model**: partially: `effect_balance` over the writes an operator must keep
together.
**Reproduce**: inject an exception from a double between write 1 and write 2;
assert the invariant still holds or is compensated.
**Severity**: high for a demonstrated broken business invariant; critical
requires supported severe loss or corruption under the authoritative rubric.

## 7. Idempotency and re-entry (closure under repetition)

**What**: applying the same operator twice (queue retry, redelivered webhook,
double click) must leave the system in the same state as applying it once.
**Detect**: find the re-invokable entry points (webhooks, queue handlers,
crons) and check for dedup (event id, marker, UPSERT, idempotency key). An
`append` or `+=` in a webhook handler without dedup is the classic pattern.
An existing marker is not enough: trace a failed first delivery and its
retry, and delayed replay after other valid operations. A marker written
before successful processing may suppress recovery even if successful
duplicates are harmless. Separate idempotency of completed effects from
retryability after failure; use check 6 for lost progress on partial failure.
**Model**: `effect_once_per_event` and `retry_applies_after_failure` over
`events` with their `dedup` policy; the counterexample gives the exact
duplicate, failed-then-retry or delayed-replay sequence.
**Reproduce**: deliver the same event twice; deliver it first in a rejecting
state and retry after the state allows it; replay it after a later valid
cycle. Assert one effect, and that the retry applies.
**Severity**: high for duplicated visible effects or lost business progress;
critical only with supported severe financial or operational impact.

## 8. Concurrency

**What**: two operators acting on the same element at the same time.
**Detect**: look for read-modify-write without lock or version (read total,
add, save); states two flows can mutate (user + job); `SELECT` then `UPDATE`
without `FOR UPDATE`/an atomic claim. Ask whether the operators commute — if
order changes the result and nothing serializes them, there is a lost update.
**Model**: orderings of the steps of two flows, written as separate operators;
real thread interleavings are out of the model.
**Reproduce**: write the interleaving step by step (read A, read B, write A,
write B) with explicit order, never threads; assert no update is lost.
**Severity**: high for a concrete business-state violation; critical requires
supported severe impact. Medium if the window is theoretical and the domain
tolerates it.

## 9. Symmetry / operator duality

**What**: operators without an inverse or cycle closer: open/close,
lock/release, hold/resume, subscribe/unsubscribe, pause/resume.
**Detect**: for every operator that acquires, marks, or enters a special
state, find who releases/unmarks/exits. If nothing does — or only a manual
path does (hand-run SQL) — it is a structural leak.
**Model**: partially: `absorbing_nonterminal` for an enter without exit.
**Reproduce**: acquire or enter, run every operator the system offers, assert
the release or exit happened or is reachable.
**Severity**: high if it accumulates resources or blocks business flow;
medium if a manual exit is documented.

## 10. Minimal expression (double source of truth)

**What**: a derivable component also materialized as a primitive.
**Detect**: stored values that are also computed (saved total +
`sum(items)`); replicas without invalidation; caches without TTL or an
invalidation event; the same concept modeled in two places with different
update rules. Check whether ALL writers of the primitive also update the
derived value (or vice versa) — if one does not, they already drift.
Also trace mutable inputs or returned references: a caller retaining an item
stored by reference may change the underlying values outside those guarded
writers. Require a concrete accessible alias path and state its ownership
and mutation condition; do not infer arbitrary external writes without one.
**Model**: not formalizable (data values are abstracted).
**Reproduce**: mutate one copy through the writer or alias path you cited and
assert both copies still agree.
**Severity**: high if anything decides on the value that drifts; medium if
it is only displayed and can be recomputed from the source of truth, even
when it already shows a wrong number (the rubric's medium says the same).

## 11. System limits

**What**: requirements (current or imminent) outside the set representable by
the current components.
**Detect**: hacks are the evidence — hardcoded special cases, magic strings
encoding unmodeled semantics, "temporary" parameters, comments saying "this
does not support X". State the limit positively: "the system cannot represent
Y because component Z is missing" (evens + addition cannot make 7 without an
odd number).
**Model**: not formalizable; decide from the code.
**Reproduce**: usually not reproducible: a limit is the absence of a
capability. Keep it textual.
**Severity**: medium by default (structural debt), also when the business is
already asking for the unrepresentable figure — a pending request raises
priority, not damage. High only when the hack produces incorrect behavior
users can observe today (a wrong price, a refused valid order).

## 12. Feedback loops

**What**: components whose output feeds their own input with amplification:
retries that create more load that creates more failures that create more
retries; compensations that trigger the flow they compensate; alerts that
cause actions that cause alerts.
**Detect**: map cycles in the call/event graph (retry + queue + timeout +
trigger). Ask for the damper: backoff, circuit breaker, retry cap, dedup. A
cycle without a damper is an amplification loop waiting for its day.
For timeout-driven loops, state the required latency/deadline condition.
Do not infer that timeouts are frequent merely because providers are called
"slow"; use measurements or explicit bounds, or mark frequency not verifiable.
**Model**: not formalizable as a loop with timing; a retry-without-cap shows
as unbounded redelivery.
**Reproduce**: run the loop with a logical clock and a step cap through a
`BaseException` raised by a double, which stops the loop without changing the
code under test; assert the damper stops it within the cap. State any latency assumption.
**Severity**: high without a damper on a critical path; medium with a partial
damper.

---

## Declared vs built (cross-cutting)

Transversal to all checks: the README/spec/docstring promises the
*silhouette* and the code builds the *figure*. When they diverge, report the
INCONSISTENCY citing **both** pieces of evidence (the declaration and the
code) — it is the most useful finding for the team because nobody needs to
decide which one is right to know something is wrong.
