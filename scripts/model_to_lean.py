#!/usr/bin/env python3
"""Emit a core Lean 4 encoding of a model, and check a finished proof.

Usage:
    python3 scripts/model_to_lean.py emit MODEL.json [--out FILE.lean]
        [--only INVARIANT_ID] [--proofs-from PROOFS.lean]
    python3 scripts/model_to_lean.py check FIX_MODEL.json CURRENT_MODEL.json
        PROOFS.lean --target INVARIANT_ID [--timeout 300]

`emit` writes the `built` machine of the model as Lean 4 with no Mathlib:
`Status`, `Step` (operators and event deliveries with a `Nat` id), `Sys`,
`step`, `run`, `init`, one `inv_<id>` per invariant and one theorem
`inv_<id>_holds : ∀ xs, inv_<id> (run init xs)` whose body is `sorry` between
`-- BEGIN PROOF <id>` / `-- END PROOF <id>` markers. Helper lemmas go between
`-- BEGIN LEMMAS` / `-- END LEMMAS`. `--only` keeps a single invariant.

`check` never trusts the edited file's statements: it re-emits the fix model
and the current model, both restricted to the target invariant, and inserts
only the PROOF and LEMMAS blocks taken from PROOFS.lean. It prints JSON with
`proved` only if all of these hold:
- the blocks contain no `sorry`, `admit`, `axiom`, `opaque` or extern;
- the fix file compiles and `#print axioms` for the target lists only
  `propext`, `Classical.choice` and `Quot.sound`;
- the mutant (the current model with the same blocks) fails to compile with
  an error inside the lemmas or the target proof, not elsewhere and not by
  timing out.
Otherwise `rejected` (with reasons), or `lean_unavailable` when `lean` is
not on PATH (do not call it then; record "proof not attempted").

This proves properties of the extracted model, not of the code: report it
together with the model<->code conformance result. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from systemic_model import Model, ModelError, Transition, load_model  # noqa: E402

STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


def ident(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not clean or clean[0].isdigit():
        clean = "x_" + clean
    return clean


def ctor(name: str) -> str:
    return f"«{ident(name)}»"


class Encoder:
    def __init__(self, model: Model):
        self.m = model
        self.built = model.built
        self.event_of_op = {e.operator: e for e in model.events}
        states = list(self.built.states)
        for t in self.built.transitions:
            if t.target is not None and t.target not in states:
                states.append(t.target)  # closure violations stay representable
        self.states = states
        self.once = {}  # effect -> [event names producing it]
        self.forbidden = []  # invariants of kind effect_forbidden_from
        self.retry = []  # events with retry_applies_after_failure
        for inv in model.invariants:
            if inv["kind"] == "effect_once_per_event":
                self.once.setdefault(inv["effect"], [])
                for e in model.events:
                    if any(n == inv["effect"] for t in self._ts(e.operator) for n, _ in t.effects):
                        if e.name not in self.once[inv["effect"]]:
                            self.once[inv["effect"]].append(e.name)
            elif inv["kind"] == "effect_forbidden_from":
                self.forbidden.append(inv)
            elif inv["kind"] == "retry_applies_after_failure":
                if inv["event"] not in self.retry:
                    self.retry.append(inv["event"])

    def _ts(self, op: str) -> list[Transition]:
        return [t for t in self.built.transitions if t.operator == op]

    def st(self, name: str) -> str:
        return f"Status.{ctor(name)}"

    def cond(self, sources) -> str:
        if sources is None:
            return "True"
        return " ∨ ".join(f"s.status = {self.st(x)}" for x in sources)

    # ---- declarations -------------------------------------------------
    def decls(self) -> list[str]:
        out = ["inductive Status where"]
        out += [f"  | {ctor(s)}" for s in self.states]
        out += ["  deriving DecidableEq, Repr", "", "inductive Step where"]
        for op in self.built.operators:
            if op not in self.event_of_op:
                out.append(f"  | {ctor('op_' + op)}")
        for e in self.m.events:
            out.append(f"  | {ctor('ev_' + e.name)} (id : Nat)")
        out += ["  deriving DecidableEq, Repr", "", "structure Sys where", "  status : Status"]
        for e in self.m.events:
            out.append(f"  seen_{ident(e.name)} : List Nat")
        for name in self.m.effects:
            out.append(f"  eff_{ident(name)} : Int")
        for effect, events in self.once.items():
            for ev in events:
                out.append(f"  once_{ident(effect)}_{ident(ev)} : Nat → Nat")
        for inv in self.forbidden:
            out.append(f"  viol_{ident(inv['id'])} : Nat")
        for ev in self.retry:
            out.append(f"  failed_{ident(ev)} : List Nat")
            out.append(f"  applied_{ident(ev)} : List Nat")
            out.append(f"  viol_retry_{ident(ev)} : Nat")
        return out

    def init(self) -> list[str]:
        fields = [f"status := {self.st(self.built.initial)}"]
        fields += [f"seen_{ident(e.name)} := []" for e in self.m.events]
        fields += [f"eff_{ident(n)} := 0" for n in self.m.effects]
        for effect, events in self.once.items():
            fields += [f"once_{ident(effect)}_{ident(ev)} := fun _ => 0" for ev in events]
        fields += [f"viol_{ident(inv['id'])} := 0" for inv in self.forbidden]
        for ev in self.retry:
            fields += [f"failed_{ident(ev)} := []", f"applied_{ident(ev)} := []", f"viol_retry_{ident(ev)} := 0"]
        return ["def init : Sys :=", "  { " + ",\n    ".join(fields) + " }"]

    # ---- operators ----------------------------------------------------
    def apply_transition(self, t: Transition, event: str | None) -> str:
        updates = []
        if t.target is not None:
            updates.append(f"status := {self.st(t.target)}")
        for name, delta in t.effects:
            updates.append(f"eff_{ident(name)} := s.eff_{ident(name)} + ({delta} : Int)")
            if event is not None and event in self.once.get(name, []):
                f = f"once_{ident(name)}_{ident(event)}"
                updates.append(f"{f} := fun j => if j = i then s.{f} j + 1 else s.{f} j")
        for inv in self.forbidden:
            if any(n == inv["effect"] for n, _ in t.effects):
                bad = self.cond(tuple(inv["from"]))
                v = f"viol_{ident(inv['id'])}"
                updates.append(f"{v} := if {bad} then s.{v} + 1 else s.{v}")
        if not updates:
            return "some s"
        return "some { s with " + ", ".join(updates) + " }"

    def operator(self, op: str) -> list[str]:
        event = self.event_of_op.get(op)
        body = "none"
        for t in reversed(self._ts(op)):
            branch = self.apply_transition(t, event.name if event else None)
            body = branch if t.sources is None else f"if {self.cond(t.sources)} then {branch} else {body}"
        if event is None:
            params = "(s : Sys)"
        else:  # `_i` when the event id is not used, to keep Lean's linter quiet
            params = "(s : Sys) (i : Nat)" if "j = i" in body else "(s : Sys) (_i : Nat)"
        return [f"def {ident('do_' + op)} {params} : Option Sys :=", "  " + body]

    def step(self) -> list[str]:
        lines = ["def step (s : Sys) : Step → Sys"]
        for op in self.built.operators:
            if op not in self.event_of_op:
                lines.append(f"  | Step.{ctor('op_' + op)} => ({ident('do_' + op)} s).getD s")
        for e in self.m.events:
            do = ident("do_" + e.operator)
            seen = f"seen_{ident(e.name)}"
            ev = ident(e.name)
            mark = f"{{ s with {seen} := i :: s.{seen} }}"
            dup = "s"
            if e.name in self.retry:
                dup = (
                    f"if s.failed_{ev}.contains i ∧ ¬ s.applied_{ev}.contains i ∧ ({do} s i).isSome "
                    f"then {{ s with viol_retry_{ev} := s.viol_retry_{ev} + 1 }} else s"
                )

            def track(applied_expr: str, failed_expr: str) -> tuple[str, str]:
                if e.name not in self.retry:
                    return applied_expr, failed_expr
                return (
                    f"{{ {applied_expr} with applied_{ev} := i :: ({applied_expr}).applied_{ev} }}",
                    f"{{ {failed_expr} with failed_{ev} := i :: ({failed_expr}).failed_{ev} }}",
                )

            if e.dedup == "none":
                ok, bad = track("s'", "s")
                body = f"match {do} s i with | some s' => {ok} | none => {bad}"
            elif e.dedup == "mark_after_success":
                ok, bad = track(f"{{ s' with {seen} := i :: s'.{seen} }}", "s")
                body = f"if s.{seen}.contains i then {dup} else match {do} s i with | some s' => {ok} | none => {bad}"
            else:  # mark_before_success
                ok, bad = track("s'", mark)
                body = (
                    f"if s.{seen}.contains i then {dup} else "
                    f"match {do} {mark} i with | some s' => {ok} | none => {bad}"
                )
            lines.append(f"  | Step.{ctor('ev_' + e.name)} i => {body}")
        return lines

    # ---- invariants ---------------------------------------------------
    def invariant(self, inv: dict) -> list[str]:
        name = f"inv_{ident(inv['id'])}"
        kind = inv["kind"]
        if kind == "effect_once_per_event":
            events = self.once.get(inv["effect"], [])
            parts = [f"∀ i, s.once_{ident(inv['effect'])}_{ident(ev)} i ≤ 1" for ev in events] or ["True"]
            prop = " ∧ ".join(f"({p})" for p in parts)
        elif kind == "effect_balance":
            total = " + ".join(f"({int(w)} : Int) * s.eff_{ident(n)}" for n, w in inv["weights"].items())
            parts = []
            if "min" in inv:
                parts.append(f"{total} ≥ ({int(inv['min'])} : Int)")
            if "max" in inv:
                parts.append(f"{total} ≤ ({int(inv['max'])} : Int)")
            prop = " ∧ ".join(f"({p})" for p in parts) or "True"
        elif kind == "effect_forbidden_from":
            prop = f"s.viol_{ident(inv['id'])} = 0"
        else:
            prop = f"s.viol_retry_{ident(inv['event'])} = 0"
        return [f"-- {kind}: {json.dumps({k: v for k, v in inv.items() if k not in ('id', 'kind')})}",
                f"def {name} (s : Sys) : Prop := {prop}"]

    def theorem(self, inv: dict, proofs: dict[str, str]) -> list[str]:
        key = ident(inv["id"])
        body = proofs.get(key, "  sorry")
        return [
            f"theorem inv_{key}_holds : ∀ xs : List Step, inv_{key} (run init xs) := by",
            f"-- BEGIN PROOF {key}",
            body.rstrip("\n"),
            f"-- END PROOF {key}",
        ]

    def render(self, proofs: dict[str, str], lemmas: str, origin: str) -> str:
        ns = ident(self.m.name).capitalize() or "Machine"
        out = [
            f"/-! Generated by systemic `scripts/model_to_lean.py` from `{origin}`.",
            f"    Machine `{self.m.name}`. This encodes the extracted model, not the code. -/",
            "",
            f"namespace Systemic.{ns}",
            "",
        ]
        out += self.decls() + [""]
        for op in self.built.operators:
            out += self.operator(op) + [""]
        out += self.step() + [""]
        out += ["def run (s : Sys) (xs : List Step) : Sys := xs.foldl step s", ""]
        out += self.init() + [""]
        for inv in self.m.invariants:
            out += self.invariant(inv) + [""]
        out += ["-- BEGIN LEMMAS", lemmas.rstrip("\n"), "-- END LEMMAS", ""]
        for inv in self.m.invariants:
            out += self.theorem(inv, proofs) + [""]
        for inv in self.m.invariants:
            out.append(f"#print axioms inv_{ident(inv['id'])}_holds")
        out += ["", f"end Systemic.{ns}", ""]
        return "\n".join(out)


def extract_blocks(text: str) -> tuple[dict[str, str], str]:
    proofs = {
        m.group(1): m.group(2)
        for m in re.finditer(r"-- BEGIN PROOF (\S+)\n(.*?)\n?-- END PROOF \1", text, re.S)
    }
    lem = re.search(r"-- BEGIN LEMMAS\n(.*?)\n?-- END LEMMAS", text, re.S)
    return proofs, (lem.group(1) if lem else "")


def emit(model: Model, origin: str, proofs_from: Path | None = None) -> str:
    proofs, lemmas = ({}, "")
    if proofs_from is not None:
        proofs, lemmas = extract_blocks(proofs_from.read_text(encoding="utf-8"))
    return Encoder(model).render(proofs, lemmas, origin)


def only(model: Model, target: str) -> Model:
    """The model restricted to one invariant, so the proof obligation is
    exactly the target and an unrelated `sorry` cannot sink or pass it."""
    keep = tuple(inv for inv in model.invariants if inv["id"] == target)
    if not keep:
        raise ModelError(f"invariant {target!r} is not in the model")
    return replace(model, invariants=keep)


_ERROR = re.compile(r":(\d+):\d+: error")


def _lean(path: Path, timeout: int) -> tuple[int | None, str]:
    exe = shutil.which("lean")
    try:
        run = subprocess.run([exe, str(path)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout}s"
    return run.returncode, run.stdout + run.stderr


def _block_lines(text: str, key: str) -> range:
    lines = text.split("\n")
    first = next(i for i, l in enumerate(lines, 1) if l == "-- BEGIN LEMMAS")
    last = next(i for i, l in enumerate(lines, 1) if l == f"-- END PROOF {key}")
    return range(first, last + 1)


def check(fix_model: Path, current_model: Path, proofs: Path, target: str, timeout: int = 300) -> dict:
    """Re-emit both files from the models (so statements cannot be edited),
    with the proof blocks taken from `proofs`, and judge them."""
    if shutil.which("lean") is None:
        return {"status": "lean_unavailable", "reason": "`lean` is not on PATH; proof not attempted"}
    for path in (fix_model, current_model, proofs):
        if not path.is_file():
            return {"status": "rejected", "reasons": [f"missing file: {path}"]}
    key = ident(target)
    blocks, lemmas = extract_blocks(proofs.read_text(encoding="utf-8"))
    if key not in blocks:
        return {"status": "rejected", "reasons": [f"no `-- BEGIN PROOF {key}` block in {proofs.name}"]}
    reasons = []
    proof_text = re.sub(r"--.*", "", re.sub(r"/-.*?-/", "", blocks[key] + "\n" + lemmas, flags=re.S))
    for word in ("sorry", "admit"):
        if re.search(rf"\b{word}\b", proof_text):
            reasons.append(f"proof uses `{word}`")
    if re.search(r"^\s*(axiom|opaque|@\[extern|@\[implemented_by)", proof_text, re.M):
        reasons.append("proof declares an axiom or an opaque/extern definition")
    try:
        fixed = only(load_model(fix_model), target)
        current = only(load_model(current_model), target)
    except ModelError as exc:
        return {"status": "rejected", "reasons": [str(exc)]}
    work = Path(tempfile.mkdtemp(prefix="systemic-lean-"))
    fix_file, mutant_file = work / "fix.lean", work / "mutant.lean"
    fix_file.write_text(Encoder(fixed).render({key: blocks[key]}, lemmas, fix_model.name), encoding="utf-8")
    mutant_text = Encoder(current).render({key: blocks[key]}, lemmas, current_model.name)
    mutant_file.write_text(mutant_text, encoding="utf-8")

    code, out = _lean(fix_file, timeout)
    if code is None:
        reasons.append(f"proved file: {out}")
    elif code != 0 or _ERROR.search(out):
        reasons.append("proved file does not compile")
    theorem = f"inv_{key}_holds"
    axioms = None
    for m in re.finditer(r"'([^']*)' (depends on axioms: \[([^\]]*)\]|does not depend on any axioms)", out):
        if m.group(1).endswith(theorem):
            axioms = {a.strip() for a in (m.group(3) or "").split(",") if a.strip()}
    if axioms is None:
        reasons.append(f"no `#print axioms` result for {theorem}")
    else:
        extra = sorted(axioms - STANDARD_AXIOMS)
        if extra:
            reasons.append(f"non-standard axioms: {extra}")

    mcode, mout = _lean(mutant_file, timeout)
    if mcode is None:
        reasons.append(f"mutant witness: {mout}; it must fail with an error, not time out")
    else:
        lines = [int(n) for n in _ERROR.findall(mout)]
        span = _block_lines(mutant_text, key)
        if mcode == 0 and not lines:
            reasons.append("mutant witness compiles: the proof does not depend on the fix")
        elif not any(n in span for n in lines):
            reasons.append("mutant witness fails outside the proof and lemmas: unrelated error")
    return {
        "status": "rejected" if reasons else "proved",
        "target": target,
        "reasons": reasons,
        "axioms": sorted(axioms or []),
        "files": {"fix": str(fix_file), "mutant": str(mutant_file)},
        "output_tail": out[-1500:],
        "mutant_output_tail": mout[-1500:],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("emit", help="write the Lean encoding of a model")
    e.add_argument("model")
    e.add_argument("--out")
    e.add_argument("--proofs-from")
    e.add_argument("--only", metavar="INVARIANT_ID", help="encode only this invariant")
    c = sub.add_parser("check", help="accept or reject a finished proof")
    c.add_argument("fix_model", help="model of the recommended fix")
    c.add_argument("current_model", help="current (defective) model: the mutant witness")
    c.add_argument("proofs", help="Lean file holding the PROOF and LEMMAS blocks")
    c.add_argument("--target", required=True, metavar="INVARIANT_ID")
    c.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    if args.cmd == "emit":
        try:
            model = load_model(args.model)
            if args.only:
                model = only(model, args.only)
        except (ModelError, OSError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
        text = emit(model, Path(args.model).name, Path(args.proofs_from) if args.proofs_from else None)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(json.dumps({"written": args.out}))
        else:
            sys.stdout.write(text)
        return 0
    result = check(Path(args.fix_model), Path(args.current_model), Path(args.proofs), args.target, args.timeout)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] != "rejected" else 1


if __name__ == "__main__":
    sys.exit(main())
