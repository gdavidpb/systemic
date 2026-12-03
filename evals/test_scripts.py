"""Unit tests for the skill's deterministic scripts.

They exercise `scripts/check_model.py`, `scripts/run_repro.py` and
`scripts/model_to_lean.py` against the example models in `evals/models/`,
which are hand-written extractions of the fixtures. Standard library only.
"""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
MODELS = Path(__file__).resolve().parent / "models"
ADAPTERS = Path(__file__).resolve().parent / "adapters"
sys.path.insert(0, str(SCRIPTS))

import check_model  # noqa: E402
import model_to_lean  # noqa: E402
import run_repro  # noqa: E402
from systemic_model import ModelError, parse_model  # noqa: E402


def raw(name):
    return json.loads((MODELS / f"{name}.json").read_text())


def checked(data, bound=6):
    return check_model.run(parse_model(data), bound)


def verdicts(result):
    return {i["id"]: i for i in result["invariants"]}


def steps(inv):
    return [f"{s['step']}:{s['outcome']}" for s in inv["counterexample"]]


class CheckModel(unittest.TestCase):
    def test_orders_structure(self):
        s = checked(raw("orders"))["structural"]
        self.assertEqual([c["writes"] for c in s["closure_violations"]], ["refund_pending"])
        self.assertEqual(s["unreachable"], ["in_review"])
        self.assertTrue(any(e["state"] == "canceled" and e["to"] == "shipped" for e in s["terminal_exits"]))
        diff = s["declared_vs_built"]
        self.assertIn({"state": "pending_payment", "operator": "review", "to": "in_review"},
                      diff["declared_missing_in_built"])
        self.assertIn({"state": "shipped", "operator": "cancel", "to": "canceled"},
                      diff["built_allows_undeclared"])

    def test_orders_duplicate_webhook(self):
        inv = verdicts(checked(raw("orders")))["payment-once"]
        self.assertEqual(inv["verdict"], "violated")
        self.assertEqual(steps(inv), ["payment#1:applied", "payment#1:applied"])

    def test_invoice_counterexamples_are_minimal(self):
        v = verdicts(checked(raw("guarded-elsewhere")))
        self.assertEqual(steps(v["refund-once"]), ["refund#1:applied", "refund#1:applied"])
        self.assertEqual(steps(v["payment-retry"]),
                         ["payment#1:rejected", "issue:applied", "payment#1:duplicate"])
        self.assertEqual(steps(v["refund-only-paid"]), ["refund#1:applied"])
        self.assertEqual(v["refunds-covered"]["verdict"], "violated")

    def test_fixed_invoice_model_holds_up_to_bound(self):
        data = copy.deepcopy(raw("guarded-elsewhere"))
        data["built"]["transitions"][-1]["from"] = ["paid"]  # refund guarded
        for event in data["events"]:
            event["dedup"] = "mark_after_success"  # mark only after success
        result = checked(data)
        self.assertEqual({i["verdict"] for i in result["invariants"]}, {"holds_up_to_bound"})
        self.assertEqual(result["structural"]["declared_vs_built"]["built_allows_undeclared"], [])

    def test_clean_ticket_has_nothing(self):
        result = checked(raw("clean-ticket"))
        s = result["structural"]
        for key in ("closure_violations", "unreachable", "absorbing_nonterminal",
                    "dead_transitions", "terminal_exits"):
            self.assertEqual(s[key], [], key)
        self.assertFalse(any(v for v in s["declared_vs_built"].values()))

    def test_truncation_is_reported_not_hidden(self):
        result = check_model.run(parse_model(raw("guarded-elsewhere")), 6, max_states=1)
        self.assertTrue(result["truncated"])

    def test_malformed_model_is_rejected(self):
        bad = raw("orders")
        bad["events"][0]["dedup"] = "sometimes"
        with self.assertRaises(ModelError):
            parse_model(bad)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"schema": "other"}, f)
        proc = subprocess.run([sys.executable, str(SCRIPTS / "check_model.py"), f.name],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


class RunRepro(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="systemic-repro-"))
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name, body):
        path = self.dir / name
        path.write_text(textwrap.dedent(body))
        return path

    def test_classification(self):
        cases = {
            "test_fails.py": ("self.assertEqual(1, 2, 'expected behavior')", "fail", "reproduced"),
            "test_passes.py": ("self.assertEqual(1, 1)", "fail", "refuted"),
            "test_raises.py": ("raise KeyError('setup broke')", "fail", "error"),
            "test_fixed.py": ("self.assertTrue(True)", "pass", "fix_checked"),
            "test_still.py": ("self.assertTrue(False)", "pass", "fix_failed"),
        }
        for name, (line, expect, status) in cases.items():
            with self.subTest(name=name):
                path = self.write(name, f"""
                    import unittest
                    class T(unittest.TestCase):
                        def test_it(self):
                            {line}
                    """)
                self.assertEqual(run_repro.run_test(path, 30, expect)["status"], status)

    def test_skipped_and_expected_failures_are_not_evidence(self):
        for name, decorator in (("test_skip.py", "@unittest.skip('later')"),
                                ("test_xfail.py", "@unittest.expectedFailure")):
            path = self.write(name, f"""
                import unittest
                class T(unittest.TestCase):
                    {decorator}
                    def test_it(self):
                        self.assertTrue(False)
                """)
            for expect in ("fail", "pass"):
                with self.subTest(name=name, expect=expect):
                    self.assertEqual(run_repro.run_test(path, 30, expect)["status"], "error")

    def test_any_file_name_is_loaded(self):
        path = self.write("test_x__fix-money.py", """
            import unittest
            class T(unittest.TestCase):
                def test_it(self):
                    self.assertEqual(1, 2)
            """)
        self.assertEqual(run_repro.run_test(path, 30, "fail")["status"], "reproduced")

    def test_empty_file_and_timeout_are_errors(self):
        empty = self.write("test_empty.py", "x = 1\n")
        self.assertEqual(run_repro.run_test(empty, 30, "fail")["status"], "error")
        slow = self.write("test_slow.py", """
            import time, unittest
            class T(unittest.TestCase):
                def test_it(self):
                    time.sleep(5)
            """)
        result = run_repro.run_test(slow, 1, "fail")
        self.assertEqual(result["status"], "error")
        self.assertIn("timeout", result["reason"])

    def test_conformance_of_the_invoice_model(self):
        result = run_repro.run_conformance(
            ADAPTERS / "guarded_elsewhere.py", MODELS / "guarded-elsewhere.json", 300, 8, 0, 60)
        self.assertEqual(result["status"], "conformant", result.get("divergence"))

    def test_conformance_catches_a_misextracted_model(self):
        data = raw("guarded-elsewhere")
        data["built"]["transitions"][-1]["from"] = ["paid"]  # claims a guard the code lacks
        model = self.dir / "wrong.json"
        model.write_text(json.dumps(data))
        result = run_repro.run_conformance(ADAPTERS / "guarded_elsewhere.py", model, 300, 8, 0, 60)
        self.assertEqual(result["status"], "divergent")
        self.assertTrue(result["divergence"]["prefix"][-1]["step"].startswith("refund#"))


class ModelToLean(unittest.TestCase):
    def test_emit_encodes_every_invariant_as_a_theorem(self):
        text = model_to_lean.emit(parse_model(raw("guarded-elsewhere")), "guarded-elsewhere.json")
        for key in ("refund_once", "payment_retry", "refund_only_paid", "refunds_covered"):
            self.assertIn(f"theorem inv_{key}_holds : ∀ xs : List Step", text)
            self.assertIn(f"#print axioms inv_{key}_holds", text)
        self.assertIn("namespace Systemic.Invoice", text)
        self.assertNotIn("import Mathlib", text)

    def test_closure_violations_stay_representable(self):
        text = model_to_lean.emit(parse_model(raw("orders")), "orders.json")
        self.assertIn("| «refund_pending»", text)

    def test_keywords_are_escaped(self):
        text = model_to_lean.emit(parse_model(raw("clean-ticket")), "clean-ticket.json")
        self.assertIn("| «open»", text)

    def test_proofs_are_copied_into_the_mutant(self):
        proved = model_to_lean.emit(parse_model(raw("guarded-elsewhere")), "fixed.json")
        proved = proved.replace("-- BEGIN PROOF refund_once\n  sorry",
                                "-- BEGIN PROOF refund_once\n  intro xs\n  exact helper xs")
        proved = proved.replace("-- BEGIN LEMMAS\n", "-- BEGIN LEMMAS\ntheorem helper : True := trivial")
        with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False) as f:
            f.write(proved)
        mutant = model_to_lean.emit(parse_model(raw("guarded-elsewhere")), "current.json", Path(f.name))
        self.assertIn("  intro xs\n  exact helper xs", mutant)
        self.assertIn("theorem helper : True := trivial", mutant)

    def test_emit_matches_golden(self):
        # Pins the dedup, retry and effect encodings; regenerate deliberately with
        # `model_to_lean.py emit evals/models/guarded-elsewhere.json --out ...`.
        text = model_to_lean.emit(parse_model(raw("guarded-elsewhere")), "guarded-elsewhere.json")
        self.assertEqual(text, (MODELS / "guarded-elsewhere.lean").read_text())

    def test_only_keeps_one_invariant(self):
        text = model_to_lean.emit(model_to_lean.only(parse_model(raw("guarded-elsewhere")), "refund-once"), "x")
        self.assertIn("inv_refund_once_holds", text)
        self.assertNotIn("inv_payment_retry_holds", text)
        self.assertNotIn("viol_retry_payment", text)

    @unittest.skipUnless(shutil.which("lean"), "lean is not installed")
    def test_generated_encoding_compiles(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for name in ("guarded-elsewhere", "orders", "clean-ticket"):
            path = tmp / f"{name}.lean"
            path.write_text(model_to_lean.emit(parse_model(raw(name)), f"{name}.json"))
            proc = subprocess.run(["lean", str(path)], capture_output=True, text=True, timeout=300)
            self.assertNotRegex(proc.stdout + proc.stderr, r":\d+:\d+: error", name)


@unittest.skipUnless(shutil.which("lean"), "lean is not installed")
class RealLeanProof(unittest.TestCase):
    """End to end with a real proof: refund exactly-once holds on the fix model
    for every sequence, and the same proof breaks on the current model."""

    def test_fix_is_proved_and_a_partial_fix_is_not(self):
        proofs = MODELS / "refund-once.proofs.lean"
        result = model_to_lean.check(MODELS / "guarded-elsewhere-fix.json",
                                     MODELS / "guarded-elsewhere.json", proofs, "refund-once")
        self.assertEqual(result["status"], "proved", result["reasons"])
        self.assertLessEqual(set(result["axioms"]), model_to_lean.STANDARD_AXIOMS)
        # A status guard alone (refund events still not deduplicated) is not enough.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        partial = raw("guarded-elsewhere-fix")
        partial["events"][1]["dedup"] = "none"
        (tmp / "partial.json").write_text(json.dumps(partial))
        rejected = model_to_lean.check(tmp / "partial.json", MODELS / "guarded-elsewhere.json",
                                       proofs, "refund-once")
        self.assertEqual(rejected["status"], "rejected")


FAKE_LEAN = """#!/usr/bin/env python3
# Stand-in for `lean`: the fix file (origin model-fix.json) compiles and prints
# its axioms; the mutant fails where FAKE_LEAN_MODE says.
import os, re, sys
path = sys.argv[1]
text = open(path).read()
mode = os.environ.get("FAKE_LEAN_MODE", "good")
theorem = re.search(r"theorem (inv_\\w+_holds)", text).group(1)
if "model-fix.json" in text:
    axioms = "propext, Classical.choice" if mode != "bad_axiom" else "propext, mySecret"
    print(f"'Systemic.Invoice.{theorem}' depends on axioms: [{axioms}]")
    sys.exit(0)
if mode == "mutant_compiles":
    sys.exit(0)
lines = text.split("\\n")
if mode == "mutant_unrelated":
    line = 1
else:
    line = next(i for i, l in enumerate(lines, 1) if l.startswith("-- BEGIN PROOF")) + 1
print(f"{path}:{line}:2: error: unsolved goals")
sys.exit(1)
"""


class LeanAcceptance(unittest.TestCase):
    """`model_to_lean.check` against a fake `lean`, so the gate is tested even
    where Lean is not installed."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="systemic-lean-test-"))
        self.addCleanup(shutil.rmtree, self.dir)
        current = raw("guarded-elsewhere")
        fixed = copy.deepcopy(current)
        fixed["built"]["transitions"][-1]["from"] = ["paid"]
        for event in fixed["events"]:
            event["dedup"] = "mark_after_success"
        self.current = self.dir / "model.json"
        self.fixed = self.dir / "model-fix.json"
        self.current.write_text(json.dumps(current))
        self.fixed.write_text(json.dumps(fixed))
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        lean = bin_dir / "lean"
        lean.write_text(FAKE_LEAN)
        lean.chmod(0o755)
        self.env = {"PATH": f"{bin_dir}:" + os.environ.get("PATH", "")}

    def proofs(self, body="  intro xs\n  exact proof_of xs", lemmas="theorem proof_of : True := trivial"):
        text = model_to_lean.emit(model_to_lean.only(parse_model(raw("guarded-elsewhere")), "refund-once"), "p")
        text = text.replace("-- BEGIN PROOF refund_once\n  sorry", f"-- BEGIN PROOF refund_once\n{body}")
        text = text.replace("-- BEGIN LEMMAS\n", f"-- BEGIN LEMMAS\n{lemmas}")
        path = self.dir / "proofs.lean"
        path.write_text(text)
        return path

    def check(self, mode="good", proofs=None):
        with unittest.mock.patch.dict(os.environ, {**self.env, "FAKE_LEAN_MODE": mode}):
            return model_to_lean.check(self.fixed, self.current, proofs or self.proofs(), "refund-once")

    def test_accepts_a_proof_that_breaks_on_the_mutant(self):
        result = self.check()
        self.assertEqual(result["status"], "proved", result["reasons"])
        self.assertEqual(result["axioms"], ["Classical.choice", "propext"])

    def test_rejects_sorry(self):
        result = self.check(proofs=self.proofs(body="  sorry"))
        self.assertIn("proof uses `sorry`", result["reasons"])

    def test_rejects_new_axioms(self):
        result = self.check(proofs=self.proofs(lemmas="axiom cheat : False"))
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(self.check("bad_axiom")["reasons"], ["non-standard axioms: ['mySecret']"])

    def test_rejects_a_mutant_that_compiles_or_fails_elsewhere(self):
        self.assertIn("mutant witness compiles: the proof does not depend on the fix",
                      self.check("mutant_compiles")["reasons"])
        self.assertIn("mutant witness fails outside the proof and lemmas: unrelated error",
                      self.check("mutant_unrelated")["reasons"])

    def test_rejects_missing_files_and_blocks(self):
        with unittest.mock.patch.dict(os.environ, self.env):
            missing = model_to_lean.check(self.fixed, self.dir / "nope.json", self.proofs(), "refund-once")
            self.assertEqual(missing["status"], "rejected")
            other = model_to_lean.check(self.fixed, self.current, self.proofs(), "payment-retry")
            self.assertEqual(other["status"], "rejected")

    def test_without_lean_never_claims_a_proof(self):
        with unittest.mock.patch.dict(os.environ, {"PATH": str(self.dir)}):
            result = model_to_lean.check(self.fixed, self.current, self.proofs(), "refund-once")
        self.assertEqual(result["status"], "lean_unavailable")


class ModelValidation(unittest.TestCase):
    def rejects(self, mutate):
        data = raw("guarded-elsewhere")
        mutate(data)
        with self.assertRaises(ModelError):
            parse_model(data)

    def test_invariant_fields_are_validated(self):
        self.rejects(lambda d: d["invariants"][0].pop("effect"))
        self.rejects(lambda d: d["invariants"][0].update(effect="refnud"))
        self.rejects(lambda d: d["invariants"][1].update(event="paymnet"))
        self.rejects(lambda d: d["invariants"][2].update({"from": "unpaid"}))
        self.rejects(lambda d: d["invariants"][3].update(weights={"payment": 1.5}))

    def test_two_events_cannot_share_an_operator(self):
        self.rejects(lambda d: d["events"].append({"name": "refund_retry", "operator": "refund"}))

    def test_overlapping_transitions_are_rejected(self):
        self.rejects(lambda d: d["built"]["transitions"].append(
            {"operator": "issue", "from": ["draft"], "to": "void"}))


if __name__ == "__main__":
    unittest.main()
