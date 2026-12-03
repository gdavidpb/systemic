# Executable evidence — model, checker, reproducers, conformance, proof

Operational guide for the executable side of the analysis. Read it in
Phase 1, and keep it open through Phase 3. The reasons behind each mechanism,
with sources, live in `references/formal-foundations.md`; you do not need to
read that file to run an audit.

All scripts live in this skill's `scripts/` directory, use only the Python
standard library, and print JSON. Call them with the skill directory's
absolute path, for example `python3 <SKILL_DIR>/scripts/check_model.py`.

## 0. Ground rules (non-negotiable)

- **Never modify the user's code.** No edits, no new files inside the
  analyzed project other than the report in `systemic-out/`. Fix checks run on
  a copy in the scratch directory.
- **Scratch directory**: `<scratch>/systemic/<scope-slug>/` (written `$W`
  below), where `<scratch>`
  is the session's scratchpad directory when the environment provides one,
  otherwise `${TMPDIR:-/tmp}`. Everything this guide writes goes there:
  `model.json`, tests, adapters, Lean files, patched copies.
- **What may execute**: in-process code with local doubles and logical time.
  Never the network, credentials, a real database, queue or external
  service, a package install, or code whose side effects leave the process
  (files outside the scratch directory, subprocesses, emails). When a step
  would need any of those, do not run it: mark the finding `not executable`
  with the reason.
- **Languages**: Python first. Another language only when its runtime and
  the project's test runner are already installed and the test needs no
  network; otherwise `not executable`.
- **Executable evidence never replaces the honesty rule.** Every finding
  still cites the code or document you read. A counterexample on the model is
  a lead, not a finding, until the code shows it.

## 1. The model file (`model.json`)

Write it in Phase 1, after the tables and machines. One file per machine
worth checking (a lifecycle with transitions, events or effects). Schema
`systemic-model/1`:

```json
{
  "schema": "systemic-model/1",
  "machine": "invoice",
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
      {"operator": "pay", "from": ["issued"], "to": "paid",
       "effects": ["payment"], "guard": "record_payment status check",
       "source": "api.py:8"},
      {"operator": "refund", "from": "*", "to": "issued",
       "effects": [{"name": "refund", "delta": 1}], "source": "webhooks.py:37"}
    ]
  },
  "events": [
    {"name": "payment", "operator": "pay", "dedup": "mark_before_success"},
    {"name": "refund", "operator": "refund", "dedup": "none"}
  ],
  "ids_per_event": 2,
  "invariants": [
    {"id": "refund-once", "kind": "effect_once_per_event", "effect": "refund"}
  ]
}
```

Field rules:

- `built.states` are the values the code **declares** (enum, constant set,
  CHECK constraint). A transition may write a value outside them: that is how
  a closure violation is recorded, never "fixed" in the model.
- `built.terminal`: the code's explicit final set (`FINAL_STATUSES`, an
  `is_final` check). When the code declares none, list the declared terminal
  states that no built transition leaves, and say so in the analysis ("final
  by construction"). The checker's `terminal_only_declared` and
  `absorbing_nonterminal` then flag only real divergences: a declared final
  state the code can leave, or a state with no exit that nobody declared final.
- `from`: a list of statuses, or `"*"` when the code does not check the
  current status. Record the guard as it is enforced (decorator, caller,
  middleware), and cite where. `to: null` means the status does not change.
- `effects`: named counters an operator changes (ledger rows, payments
  appended, stock reserved). Name them for the business fact, not the
  variable.
- `events`: re-deliverable entry points (webhooks, queue handlers, crons)
  and the operator each one calls. `dedup` is what the code does:
  `none`, `mark_after_success` (the id is recorded only when processing
  succeeds) or `mark_before_success` (recorded before processing, so a failed
  first delivery blocks its retry). Operators bound to an event are only
  reached through it.
- `invariants`, restricted to four kinds, each taken from a declared rule
  (cite it in a `source` field):
  - `effect_once_per_event` (`effect`): one event id produces the effect at
    most once. Detects duplicated delivery and delayed replay.
  - `effect_balance` (`weights`, `min` and/or `max`): a weighted sum of
    effect counters stays in range, for example refunds never exceed
    payments.
  - `retry_applies_after_failure` (`event`): a delivery rejected earlier and
    redelivered when its guard holds must apply, not be dropped as a
    duplicate.
  - `effect_forbidden_from` (`effect`, `from`): the effect never happens
    while the status is in `from`.
- The model abstracts data: amounts, totals and conditions on values are
  not represented. Data-dependent behavior stays in the textual analysis.

**Double intent.** `declared` comes ONLY from the declarations: README,
specs, docstrings, enum comments, API docs. `built` comes ONLY from the code.
Build them separately, without letting one fill gaps in the other. If there
is no declaration of a lifecycle, omit `declared`.

**Triage each discrepancy** the checker reports between them, and each
counterexample before citing it. A shortest counterexample is a witness of
the mechanism, not necessarily the realistic trigger: before writing the
finding, look for the plausible conditions that produce the same sequence
(for a payment rejected while `draft`, any first delivery that fails), state
them, and set confidence by how well the material supports them.

1. The declared intent was inferred wrongly (a later document section, a
   documented limit, or a declared terminal state settles it): correct
   `declared` and record a rejected candidate with that evidence.
2. The code contradicts a clear declaration: INCONSISTENCY, citing both.
3. The material does not decide which is right: AMBIGUITY, with the question
   that decides it.

## 2. Bounded checking (`check_model.py`)

```
python3 <SKILL_DIR>/scripts/check_model.py $W/model.json --bound 6
```

The output has two parts:

- `structural`: `closure_violations` (check 1), `unreachable`,
  `absorbing_nonterminal`, `dead_transitions` (check 4), `terminal_exits`,
  the state × operator `matrix` with `unguarded:` cells (checks 3 and 5), and
  `declared_vs_built` (the cross-cutting divergence).
- `invariants`: for each one, `violated` with a shortest `counterexample`
  (one step per line: step, outcome, resulting status), or
  `holds_up_to_bound`, or `inconclusive_truncated` when the state cap was
  hit (raise `--max-states` or narrow the model; never report it as holds).

The exploration covers every sequence of at most `k` steps over the
operators and event deliveries with small id pools (`ids_per_event`), so
duplicated deliveries, reorderings, a retry after a rejected delivery and a
delayed replay are all included. Default `k` = 6. Report the bound with the
result. "No violation up to `k` events" is the claim; "proved" never is.

The checker informs the verdict, it does not replace it:

- A structural item or counterexample becomes a draft finding only after you
  locate it in the code (the `source` fields point there).
- Checks 2, 10 and 11, and the semantic parts of 9 and 12, are not
  formalizable here; decide them from the code as before.
- A model that took shortcuts (guards you did not trace, effects you guessed)
  yields shortcuts. Conformance (section 4) is how you find out.

## 3. Reproducers (Phase 3, gate 4)

For every finding that survived gates 1–3, try to write one reproducer test.

**Eligibility**: the code path runs in-process with local doubles (section
0). Otherwise record `not executable` and the reason in a few words: "design
document only", "depends on the external refund service", "needs a database
session", "module requires package X, not installed".

**Template** (Python, stdlib `unittest`):

```python
"""Reproducer for: <finding title>. Evidence: <file:line>."""
import importlib, sys, types, unittest

import itertools

# Absolute path of the analyzed package. Rerunning elsewhere: edit this line.
PROJECT = "<absolute path to the package directory under analysis>"
_FRESH = itertools.count()


def load(*modules):
    # Import the user's package under a fresh private name on every call, so
    # module-level state (dedup sets, in-memory ledgers) never leaks between
    # tests, and the user's files are never touched.
    name = f"_systemic_target_{next(_FRESH)}"
    pkg = types.ModuleType(name)
    pkg.__path__ = [PROJECT]
    sys.modules[name] = pkg
    return [importlib.import_module(f"{name}.{m}") for m in modules]


class Reproducer(unittest.TestCase):
    def test_<expected_behavior>(self):
        models, operations = load("models", "operations")
        order = models.Order("o-1")
        # trigger: the concrete sequence from the finding
        ...
        # assert the EXPECTED behavior (the declared rule); it fails today
        self.assertIn(order.status, models.STATUS,
                      "refund must leave the order in a declared status")
```

Rules:

- The assertion states the **expected** behavior named in the finding (the
  declared rule or the functional consequence), with a message a reader
  understands. The test fails today because the defect exists.
- Assert the functional consequence, not an internal detail: "the retried
  payment pays the invoice", not "`_seen_events` has one element".
- Doubles replace external collaborators (couriers, providers, clocks)
  through the parameters the code already takes. If the code hard-wires a
  real client, the path is not executable.
- Use logical time and explicit step order. A concurrency or ordering
  finding becomes a deterministic interleaving written step by step; never
  threads and sleeps.
- A `check_model.py` counterexample translates one-to-one into the test's
  step sequence.
- Per-check patterns are listed under **Reproduce** in `checks.md`.

**Run and classify**:

```
python3 <SKILL_DIR>/scripts/run_repro.py $W/test_<finding>.py --timeout 60
```

- `reproduced`: every test failed through an assertion. The finding gains
  the `reproduced` rung; confidence may be high.
- `refuted`: the tests pass. The claimed behavior did not occur. Return the
  finding to gate 2: either the trigger is wrong (fix the test and rerun) or
  a defense exists (the finding becomes a rejected candidate, with the test as
  the evidence that killed it).
- `error`: an exception other than an assertion, an empty file, a timeout,
  a skipped test or an `@expectedFailure`, or a mix of failing and passing
  tests (split them: one claim per file).
  It is not evidence either way. Fix the setup and retry at most twice; then
  record `not executable` with the cause.

**Fix check** (high and critical findings, optional otherwise): copy the
analyzed package into its own folder under the scratch directory (one folder
per candidate fix), apply the recommendation there, copy the test with
`PROJECT` pointing at the patched folder, and run it with `--expect pass`.
`fix_checked` confirms the recommendation; `fix_failed` means the
recommendation is wrong or incomplete: correct it before reporting. This also
settles root-cause grouping: if one patch makes two reproducers pass, they
share a root cause; if not, keep them separate.

## 4. Model ↔ code conformance

Run it before relying on any counterexample or proof from the model, when
the machine's code is executable. Write an adapter in the scratch directory:

```python
"""Conformance adapter for the invoice lifecycle (a worked example)."""
import importlib, itertools, sys, types

PROJECT = "<absolute path to the package directory under analysis>"
_FRESH = itertools.count()
ROUTES = {"payment": ("/webhooks/payment", "P"), "refund": ("/webhooks/refund", "R")}
# Only effects the code itself records; leave out effects with no counter.
OBSERVED_EFFECTS = {"refund"}


def make():
    """A fresh system in the model's initial state. Reload the package under
    a new name so module-level state starts empty."""
    name = f"_systemic_adapter_{next(_FRESH)}"
    pkg = types.ModuleType(name)
    pkg.__path__ = [PROJECT]
    sys.modules[name] = pkg
    mods = {m: importlib.import_module(f"{name}.{m}")
            for m in ("models", "operations", "webhooks")}
    invoice = mods["models"].Invoice("invoice-1")
    mods["operations"].add_line(invoice, mods["models"].LineItem("SKU", 1, 100))
    return types.SimpleNamespace(invoice=invoice, **mods)


def apply(system, step):
    """step = {"kind": "op", "name": ...} or
    {"kind": "event", "name": ..., "id": 1}. Let the code raise when it rejects
    the step; return "duplicate" when it drops it; otherwise return None."""
    if step["kind"] == "op":
        getattr(system.operations, step["name"])(system.invoice)
        return None
    path, prefix = ROUTES[step["name"]]
    event = {"id": f"{prefix}{step['id']}", "amount": 100}
    return system.webhooks.ROUTES[path](system.invoice, event)


def observe(system):
    return {"status": system.invoice.status,
            "effects": {"refund": len(system.webhooks.REFUNDS)}}
```

`observe` reads what the code records, never a counter the adapter keeps
itself: counting in the adapter would mirror the model and compare it with
itself. An effect the code does not record is left out of
`OBSERVED_EFFECTS`, and the report says conformance does not cover it.

```
python3 <SKILL_DIR>/scripts/run_repro.py --conformance $W/adapter.py \
    --model $W/model.json --runs 200 --length 8 --seed 0
```

- `conformant`: no divergence in the sampled sequences. Record runs, length
  and seed.
- `divergent`: the result shows the shortest diverging prefix and both
  states. The model was extracted wrongly (or the adapter is wrong): fix it,
  rerun the checker and conformance. Never report a model result that
  diverges from the code.
- When the code is not executable, conformance is `not run` and the
  finding's rung stops at `model-checked`; any proof is reported as "on the
  model, conformance not verified".


## 5. Optional proof (Phase 3, gate 5)

Check `command -v lean` first. If it fails, do not call `model_to_lean.py`
at all: record "proof not attempted (Lean not available)" and stop here.
Attempt the proof only when all hold: `lean` is available; the finding is
high or critical; its property is unbounded (any number of redeliveries, any
order, an invariant preserved by every step); conformance is `conformant`
or the code is not executable. Never install Lean.

One invariant per attempt: the one behind the finding (`<id>` below).

1. Write the model of the **recommended fix** (`$W/model-fix.json`: the
   current model with the guard, dedup policy or effect the recommendation
   changes) and confirm with `check_model.py` that it holds up to the bound.
2. `python3 <SKILL_DIR>/scripts/model_to_lean.py emit $W/model-fix.json --only <id> --out $W/proofs.lean`
   produces core Lean 4 (no Mathlib) with the theorem and `sorry` between
   `-- BEGIN PROOF <id>` / `-- END PROOF <id>`.
3. Replace the `sorry` with a proof (typically: generalize the invariant to
   one preserved by `step`, prove that by cases on the step, then induction
   over the step list with `List.foldl`). Helper lemmas go between
   `-- BEGIN LEMMAS` / `-- END LEMMAS`. Only those two blocks count: edits
   anywhere else in the file are discarded by the check.
4. `python3 <SKILL_DIR>/scripts/model_to_lean.py check $W/model-fix.json $W/model.json $W/proofs.lean --target <id>`
   re-emits both models from scratch with your two blocks and returns
   `proved` only if the blocks contain no `sorry`, `admit`, `axiom` or
   opaque/extern declarations, the fix file compiles, `#print axioms` lists
   only `propext`, `Classical.choice` and `Quot.sound`, and the same blocks
   on the CURRENT model (the mutant witness) fail with an error inside the
   lemmas or the proof — not elsewhere, and not by timing out.

Outcomes: `proved` gives the fix the `proved (unbounded)` rung ("fix proved
on the model for every order and number of redeliveries"). `rejected` or a
proof you could not finish changes nothing: the finding keeps its other
rungs, and a failed proof is never a finding, nor a reason to drop one.
`lean_unavailable`: report "proof not attempted (Lean not available)".

## 6. Evidence level per finding

Assign the highest rung actually obtained, and record what was attempted:

| Rung | Requires |
|---|---|
| `textual` | gates 1–3 passed |
| `model-checked (k)` | a counterexample within bound `k` located in the code |
| `reproduced` | `run_repro.py` status `reproduced` |
| `proved (unbounded)` | `model_to_lean.py check` status `proved` for the fix model |

Alongside the rung keep: the test path and command, the run status, the
failing assertion's message (from `failures[].trace`), the conformance
status, the fix check status, and, when a rung was not reached,
why (`not executable: <reason>`, `refuted`, `lean_unavailable`). Embed the
reproducer's code in the report so it can be rerun after the scratch
directory is gone.

## 7. Re-audit

- Re-run the reproducer embedded in the previous report (written again into
  the scratch directory) for every persisting candidate.
- `resolved` needs the reproducer to pass now (`refuted`) in addition to
  the code evidence of the fix already required.
- A reproducer that now errors because the code moved is not proof of a fix:
  rewrite it against the current code; if that is impossible, the
  antecedent is `not verified`.
