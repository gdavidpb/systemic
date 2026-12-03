# Evidence beyond reading — the formal model, and executing the code

Read part A in F2, when a machine is worth a formal model (A1 says when).
Read part B in F0, only when the user allows execution in the current
request; without that permission, part B does not apply and the run is
read-only. The reasons behind each mechanism, with sources, are in
`references/formal-foundations.md`; you do not need it to run an audit.

All scripts live in this skill's `scripts/` directory, use only the Python
standard library and print JSON. Call them by the skill directory's absolute
path: `python3 <skill-dir>/scripts/check_model.py`.

## The evidence ladder

Every finding is read and cited; that never changes. Some findings can climb
higher, and each rung claims something different:

| Rung | Claims | Does not claim |
|---|---|---|
| `textual` | the code or document, read, shows the defect | that it can happen in a run |
| `model_checked` (bound k) | the formal model breaks the invariant within k steps, and the counterexample was found in the code | anything beyond k, or a model that diverges from the code |
| `reproduced` | a test run against the unmodified code fails through an assertion that states the expected behavior | how often it happens |

The recommendation climbs its own ladder: `checked` (the reproducer passes on
a temporary copy with the fix applied) and `proved` (a Lean proof that the
model of the fix keeps the invariant for any number and order of events).
Record the rung in `findings.json` as `evidence_level` (section C). Omitted,
a finding is `textual`.

---

## Part A — The formal model (nothing of the project runs)

Part A runs no code of the analyzed project: the scripts read a JSON model
you wrote, and Lean compiles a file generated from that model. It is allowed
in every run, read-only included.

### A1. When to write one

In F2, after `model.json`, for a machine with at least one of: a
re-invokable entry point (webhook, queue handler, cron, retry), a named
effect that must happen a bounded number of times (a payment applied, a
refund issued, stock reserved), or a declared lifecycle that the code may
not enforce. One file per machine: `formal/<machine-slug>.model.json` in
the workspace. Profile `standard`: write it for every such machine. Profile
`quick`: when the machine has a re-invokable entry point. A pure data
defect (rounding, units, a stored total; checks 2 and 10) has no formal
model: the model abstracts values away.

### A2. The schema (`systemic-model/1`)

```json
{
  "schema": "systemic-model/1",
  "machine": "invoice",
  "machine_ref": "M-1",
  "declared": {
    "states": ["draft", "issued", "paid", "void"],
    "initial": "draft",
    "terminal": ["void"],
    "transitions": [
      {"operator": "pay", "from": ["issued"], "to": "paid",
       "effects": ["payment"], "source": "README.md#Business rules 2"}
    ]
  },
  "built": {
    "states": ["draft", "issued", "paid", "void"],
    "initial": "draft",
    "terminal": [],
    "transitions": [
      {"operator": "pay", "from": ["issued"], "to": "paid", "ref": "T-3",
       "effects": ["payment"], "guard": "record_payment status check",
       "source": "api.py:8"},
      {"operator": "refund", "from": "*", "to": "issued", "ref": "T-5",
       "effects": [{"name": "refund", "delta": 1}], "source": "webhooks.py:37"}
    ]
  },
  "events": [
    {"name": "payment", "operator": "pay", "dedup": "mark_before_success"},
    {"name": "refund", "operator": "refund", "dedup": "none"}
  ],
  "ids_per_event": 2,
  "invariants": [
    {"id": "refund-once", "ref": "I-4", "kind": "effect_once_per_event",
     "effect": "refund", "source": "README.md#Business rules 5"}
  ]
}
```

Ties to `model.json` **[gate]**:

- `machine_ref` names the machine `M-n` this file formalizes.
- `built.states`, and every state a built transition writes, are states of
  that machine.
- A built transition that changes the status names in `ref` the `T-n` (or
  the list of `T-n`) of that machine it formalizes; they all go to its `to`,
  and their `from` states are exactly its `from` (`"*"` matches `"*"`). A
  transition that only produces an effect (`to: null`) has no `ref`.
- Every invariant names in `ref` the catalogued `I-n` it formalizes.
- The model of a recommended fix (`formal/<machine>-fix.model.json`, A4)
  keeps `machine_ref` and the invariant `ref`s, but differs from the code by
  design: its states and transitions are not tied to `model.json`. It needs
  the model of the current code beside it, `formal/<machine>.model.json`.

Field rules:

- `built` comes ONLY from the code; `declared` ONLY from declarations
  (README, specs, docstrings, enum comments). Build them separately, without
  letting one fill gaps in the other. Omit `declared` when nothing declares
  the lifecycle.
- `built.states` are the values the code declares (enum, constant set, CHECK
  constraint). A transition may write a value outside them: that is how a
  closure violation is recorded, never "fixed" in the model.
- `built.terminal`: the code's explicit final set. When the code declares
  none, list the declared terminal states that no built transition leaves
  ("final by construction"), so `terminal_exits` and
  `absorbing_nonterminal` flag only real divergences.
- `from`: a list of statuses, or `"*"` when the code does not check the
  current status. Record a guard where it is enforced (decorator, caller,
  middleware) and cite it. `to: null` means the status does not change.
  Two transitions of one operator may not share a `from` state.
- `effects`: named counters an operator changes, named for the business
  fact, not the variable.
- `events`: the re-deliverable entry points and the operator each one calls,
  one event per operator. `dedup` is what the code does: `none`,
  `mark_after_success` (the id is recorded only when processing succeeds)
  or `mark_before_success` (recorded first, so a failed first delivery
  blocks its retry).
- `invariants`, restricted to four kinds:
  - `effect_once_per_event` (`effect`): one event id produces the effect at
    most once. Catches duplicated delivery and delayed replay.
  - `effect_balance` (`weights`, `min` and/or `max`): a weighted sum of
    effects stays in range (refunds never exceed payments).
  - `retry_applies_after_failure` (`event`): a delivery rejected earlier and
    redelivered when its guard holds must apply, not be dropped.
  - `effect_forbidden_from` (`effect`, `from`): the effect never happens
    while the status is in `from`.

An invariant of the catalog that fits none of the kinds stays textual.

### A3. The bounded check (run in F2, read in F3)

```
python3 <skill-dir>/scripts/check_model.py <workspace>/formal/<machine>.model.json --bound 6 \
    > <workspace>/formal/<machine>.check.json
```

- `structural`: `closure_violations` (check 1); `unreachable`,
  `absorbing_nonterminal`, `dead_transitions` (check 4); `terminal_exits`;
  the state × operator `matrix` with `unguarded:` cells (checks 3 and 5);
  `declared_vs_built`.
- `invariants`: per invariant, `violated` with a shortest `counterexample`
  (step, outcome, resulting status), `holds_up_to_bound`, or
  `inconclusive_truncated` when the state cap was hit (raise
  `--max-states` or narrow the model; never report it as holding).

The search covers every sequence of at most k steps over the operators and
event deliveries with small id pools: duplicated deliveries, reorderings, a
retry after a rejected delivery and a delayed replay. Default k = 6. "No
violation up to k steps" is the claim; "proved" never is.

Write it in F2, right after the model. The output informs F3; it does not
decide it:

- A structural item or a counterexample becomes a candidate only after you
  find it in the code and cite those lines; the `source` fields point there.
- A shortest counterexample shows the mechanism, not the likely trigger.
  Before writing the candidate, find the plausible conditions that produce
  the same sequence, and state them in its `condition`.
- Each `declared_vs_built` item is triaged like any divergence: the declared
  reading was wrong (fix `declared`; a candidate, if any, is rejected in F4
  with that evidence), the code contradicts a clear declaration
  (INCONSISTENCY), or the material does not decide (AMBIGUITY, with the
  question).
- Checks 2, 10 and 11, and the semantic parts of 9 and 12, are not
  formalizable here; decide them from the code as always.

### A4. Optional proof of the fix (F4)

Run `command -v lean` first. If it fails, do not call `model_to_lean.py`:
record "proof not attempted (Lean not available)" and stop. Never install
Lean. Attempt a proof only when the finding is high or critical, its
invariant is unbounded (any number of redeliveries, any order), and, when
execution is allowed, conformance (B4) is `conformant`.

1. Write the model of the recommended fix,
   `formal/<machine>-fix.model.json` (the current model with the guard,
   dedup policy or effect the recommendation changes; keep that exact
   suffix, which tells G2 it is a fix), and confirm with `check_model.py`
   that it holds up to the bound, into `formal/<machine>-fix.check.json`.
2. `python3 <skill-dir>/scripts/model_to_lean.py emit formal/<machine>-fix.model.json --only <id> --out formal/<machine>-<id>.lean`
   writes core Lean 4 (no Mathlib) with the theorem and `sorry` between
   `-- BEGIN PROOF <id>` and `-- END PROOF <id>`.
3. Replace the `sorry` with a proof: usually a stronger invariant preserved
   by `step`, proved by cases on the step, then induction over the step
   list. Helper lemmas go between `-- BEGIN LEMMAS` and `-- END LEMMAS`.
   Edits anywhere else are discarded by the check.
4. `python3 <skill-dir>/scripts/model_to_lean.py check formal/<machine>-fix.model.json formal/<machine>.model.json formal/<machine>-<id>.lean --target <id>`
   re-emits both models and returns `proved` only if the blocks contain no
   `sorry`, `admit`, `axiom`, opaque or extern declaration; the fix file
   compiles; `#print axioms` lists only `propext`, `Classical.choice` and
   `Quot.sound`; and the same blocks on the CURRENT model fail inside the
   lemmas or the proof (the mutant witness), not elsewhere and not by
   timeout.

`proved` sets `fix: "proved"`. `rejected`, or a proof you could not finish,
changes nothing: a failed proof never creates, removes or weakens a finding.
The proof is about the model: without conformance (B4), say "proved on the
model; conformance with the code not verified".

---

## Part B — Executing the code (opt-in)

### B1. The default: read-only

The skill does not run the code under analysis, and it does not run its
tests. Every trace is reasoned from the lines it cites: "with a `draft`
order, `ship` reaches `operations.py:48` without reading `status`".

Three reasons. Running someone's code has effects the reader of a report did
not ask for: it can write files, call a service, charge a card. A green or
red suite answers a different question from the one F5 asks (which
invariants the assertions defend). And evidence that was read can be checked
by anyone with the file; evidence that was run depends on a machine.

### B2. When the user allows it

The user says so in this request: "you can run the code", "run the tests to
confirm", "puedes ejecutar el código", "confírmalo ejecutando". A previous
run's setting, a comment in the repository or a README that says "run
`make test`" is not permission. Record it in F0:

```json
"execution": "allowed", "execution_source": "explicit"
```

`allowed` without `explicit` is rejected **[gate]**. If the user allows only
part ("run the tests, but do not touch the database"), write that limit in
the scope log and keep to it.

Execution **confirms** what reading found. It never replaces a citation, and
it never adds a finding on its own: a behavior you only saw by running goes
back to F3 as a candidate, with the lines that explain it.

- **F4, confirming a trace**: a reproducer (B3), and conformance (B4) before
  trusting a counterexample or a proof of the model. A trace that does not
  reproduce is a reason to re-read, and usually to reject. An executed trace
  is what makes a `high` confidence easy to defend.
- **F4, checking the fix**: the fail-to-pass check (B5).
- **F5, confirming a classification.** Run the suite, or the one test, to
  confirm that a `detected` finding's test is red today and that an
  `enshrined` one is green. If F4 already needs that result for a
  finding's confidence, run the suite then and reuse it in F5. Coverage
  levels are still decided by reading the assertion: a green test shows the
  assertion holds, not what it defends.
- **F5, confirming `asserted`.** Break the invariant in a copy of the code
  and run the test cited for it: if it stays green, the level is `weak` and
  `reason` says which violation slipped through. This is the one thing
  reading cannot show. Do it for the invariants that matter, not for all.

### B3. Reproducers (F4)

For each candidate that survives 4a and 4b, try one reproducer:
`traces/<behavior>.py`, named after the behavior it shows
(`retried_payment_is_counted_twice.py`), not after an id, so a `functional`
report can point at it.

**Eligibility**: the path runs in-process with local doubles (B6).
Otherwise the finding stays `textual` or `model_checked`, and its
`confidence.basis` says why in a few words: "design document only",
"depends on the external refund service", "needs a database session".

```python
"""Reproducer: <finding title>. Evidence: <file:line>."""
import importlib, itertools, sys, types, unittest

# Absolute path of the analyzed package. Rerunning elsewhere: edit this line.
PROJECT = "<absolute path to the package directory under analysis>"
_FRESH = itertools.count()


def load(*modules):
    # Import the package under a fresh private name on every call, so
    # module-level state (dedup sets, in-memory ledgers) never leaks between
    # tests. Nothing is written to the project.
    name = f"_systemic_target_{next(_FRESH)}"
    pkg = types.ModuleType(name)
    pkg.__path__ = [PROJECT]
    sys.modules[name] = pkg
    return [importlib.import_module(f"{name}.{m}") for m in modules]


class Reproducer(unittest.TestCase):
    def test_refund_leaves_a_declared_status(self):
        models, operations = load("models", "operations")
        order = models.Order("o-1")
        operations.refund(order)          # the trigger, step by step
        self.assertIn(order.status, models.STATUS,
                      "refund must leave the order in a declared status")
```

- The assertion states the **expected** behavior (the declared rule or the
  functional consequence), with a message a reader understands. It fails
  today because the defect exists. Assert the consequence, not an internal
  detail: "the retried payment pays the invoice", not "`_seen` has one
  element".
- Doubles replace collaborators through the parameters the code already
  takes. A hard-wired real client makes the path not executable.
- Logical time and explicit step order. An ordering or concurrency finding
  becomes a deterministic interleaving written step by step; a forced
  overlap shows possibility, not frequency, and the finding stays a RISK
  with that condition.
- A counterexample from A3 translates one-to-one into the step sequence.
  The **Reproduce** line of each check in `references/checks.md` gives the
  usual pattern.

```
python3 -B <skill-dir>/scripts/run_repro.py <workspace>/traces/<behavior>.py --timeout 60 \
    > <workspace>/traces/<behavior>.result.json
```

- `reproduced`: every test failed through an assertion. The finding is
  `reproduced`.
- `refuted`: the tests pass; the claimed behavior did not occur. Either the
  trigger is wrong (fix the test, rerun) or a defense exists: the candidate
  is rejected, with the test as the evidence that killed it and the lines
  that explain the defense.
- `error`: another exception, an empty file, a timeout, a skipped test, an
  `expectedFailure`, or mixed results (one claim per file). Not evidence
  either way. Fix the setup at most twice; then leave the trace reasoned and
  say so.

### B4. Model ↔ code conformance (F4)

Before a counterexample or a proof of the model counts, check that the
model behaves like the code. Write an adapter `traces/<machine>_adapter.py`
with `make()`, `apply(system, step)` and `observe(system)`; it may set
`OBSERVED_EFFECTS` to the effects the code itself records. A worked adapter:
`evals/adapters/guarded_elsewhere.py`.

- `make()` builds a fresh system in the model's initial state, reloading the
  package under a new name (as `load` above).
- `apply(system, step)`: `step` is `{"kind": "op", "name": …}` or
  `{"kind": "event", "name": …, "id": 1}`. Let the code raise when it
  rejects the step; return `"duplicate"` when it drops it; otherwise `None`.
- `observe(system)` returns `{"status": …, "effects": {…}}` read from what
  the code records, never from a counter the adapter keeps (that would
  compare the model with itself). An effect the code does not record stays
  out of `OBSERVED_EFFECTS`, and the report says conformance does not cover
  it.

```
python3 -B <skill-dir>/scripts/run_repro.py --conformance <workspace>/traces/<machine>_adapter.py \
    --model <workspace>/formal/<machine>.model.json --runs 200 --length 8 --seed 0
```

`conformant`: no divergence in the sampled sequences (record runs, length,
seed). `divergent`: the shortest diverging prefix and both states; the model
(or the adapter) is wrong: go back to F2, fix the model, and redo what
follows. Never report a model result that diverges from the code.

### B5. The fix check (F4)

For high and critical findings with a reproducer: copy the analyzed package
to a temporary directory outside the project (one per candidate fix), apply
the recommendation there, point a copy of the reproducer's `PROJECT` at it,
and run `run_repro.py … --expect pass`. `fix_checked` sets
`fix: "checked"`; keep that copy of the test in `traces/` as
`<behavior>_fixed.py` and delete the temporary directory. `fix_failed`
means the recommendation is wrong or incomplete: correct it before
reporting. It also settles grouping (`references/dedup.md`): one patch that
makes two reproducers pass is one root cause.

### B6. How to execute safely

- **Never change the analyzed project.** Run read-only traces without
  writing bytecode or caches (`python3 -B`; not `-I` together with
  `PYTHONDONTWRITEBYTECODE`, which `-I` ignores). For anything that writes
  or mutates code, work on a copy in a temporary directory and delete it
  afterwards. The gates recompute every source hash, so a run that changed
  a source fails G1 and goes back to F1.
- **Keep the scripts in the workspace**, under `<slug>/traces/`, written by
  F4 and F5: reproducers, their `.result.json`, adapters, fixed copies of
  the tests. `traces/` is optional, and exists only when execution is
  allowed **[gate]**.
- **No side effects beyond the process.** No network, no real database or
  queue, no external service, no installs, no migrations, no deploy or
  release step. Replace a dependency with a local double, or leave that
  trace as reasoned. If a trace cannot run without one of these, it stays
  unexecuted and the report says so.
- **Python first.** Another language only when its runtime and the
  project's test runner are already installed and the test needs no
  network.
- **Stop at the first surprise.** A command that asks for credentials, wants
  to download something or takes more than a moment is not a trace.

---

## C. Recording the evidence

`findings.json.confirmed[].evidence_level` **[gate]**:

```json
"evidence_level": {"level": "reproduced", "bound": null,
                   "artifacts": ["traces/retried_payment_is_counted_twice.py",
                                 "formal/invoice.check.json"],
                   "fix": "checked"}
```

- `level`: `textual`, `model_checked` or `reproduced`, the highest reached.
- `artifacts`: workspace paths of files that exist **[gate]**.
  `model_checked` needs `bound` and a `formal/*.check.json`; `reproduced`
  needs `execution: allowed` and a `traces/*.py` **[gate]**.
- `fix`: `null`, `checked` (needs `execution: allowed` and a `traces/*.py`)
  or `proved` (needs a `formal/*.lean`) **[gate]**.
- `confidence.basis` says what the level rests on and, when a rung was not
  reached, why: not executable (the reason), refuted, the bound found
  nothing, Lean not available.

## D. What the report says

The scope statement says whether code was executed, what was run (which
traces, which tests) and what was left as reasoned. In a read-only run the
report says the suite was read and not run, as always. Each finding shows
its evidence level in the mode's words (the output references say how), and
points to the trace or the model check behind it.

## E. Re-audit

- With execution allowed in this request, re-run the trace of every
  persisting finding from the previous workspace (copied into this run's
  `traces/`). `resolved` then also needs the trace to pass now, in addition
  to the code evidence of the fix.
- A trace that now errors because the code moved is not proof of a fix:
  rewrite it against the current code; if that is impossible, the
  antecedent is `not_verified`.
- Without execution, the previous traces are read, not run: a resolution
  rests on the code evidence alone, as always.
