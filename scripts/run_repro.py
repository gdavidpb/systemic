#!/usr/bin/env python3
"""Run a reproducer test, or a model<->code conformance check, and classify it.

Usage:
    python3 scripts/run_repro.py TEST.py [--timeout 60] [--expect fail|pass]
    python3 scripts/run_repro.py --conformance ADAPTER.py --model MODEL.json
        [--runs 200] [--length 8] [--seed 0] [--timeout 60]

Reproducer mode runs the unittest file in a child process, with a timeout,
and prints JSON with a `status`:

- `--expect fail` (default, the finding's reproducer):
  `reproduced` when every test fails through an assertion, `refuted` when
  the tests pass, `error` on any other exception, an empty file or a timeout.
- `--expect pass` (the fix check on a temporary copy):
  `fix_checked` when the tests pass, `fix_failed` when an assertion still
  fails, `error` otherwise.

Conformance mode imports an adapter that drives the real code and compares
it, step by step, with the simulator of the model's `built` machine over
seeded random sequences drawn from the model's alphabet. The adapter defines
`make()`, `apply(system, step)` and `observe(system)`, and may set
`OBSERVED_EFFECTS` to limit the comparison to effects it can see; see
`references/execution.md`. Status: `conformant`, `divergent` (with the
shortest diverging prefix found) or `error`.

The child process never receives a network or credentials guarantee from
this script: only run tests and adapters that use local doubles. Standard
library only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent

_TEST_CHILD = r"""
import importlib.util, json, sys, unittest
from pathlib import Path
path = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(path.parent))
# Load by path so any file name works (hyphens included).
spec = importlib.util.spec_from_file_location("_systemic_reproducer", path)
module = importlib.util.module_from_spec(spec)
sys.modules["_systemic_reproducer"] = module
spec.loader.exec_module(module)
suite = unittest.defaultTestLoader.loadTestsFromModule(module)
result = unittest.TestResult()
suite.run(result)
def rows(items):
    return [{"test": t.id(), "trace": tb[-1500:]} for t, tb in items]
print("__SYSTEMIC_JSON__" + json.dumps({
    "tests_run": result.testsRun,
    "failures": rows(result.failures),
    "errors": rows(result.errors),
    "skipped": len(result.skipped),
    "expected_failures": len(result.expectedFailures),
    "unexpected_successes": len(result.unexpectedSuccesses),
}))
"""


def _child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_child(args: list[str], timeout: int, cwd: Path) -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(cwd),
            env=_child_env(),
        )
    except subprocess.TimeoutExpired:
        return {"status": "error", "reason": f"timeout after {timeout}s"}
    marker = "__SYSTEMIC_JSON__"
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith(marker):
            return json.loads(line[len(marker):])
    tail = (proc.stdout + proc.stderr)[-1500:]
    return {"status": "error", "reason": "child produced no result", "output": tail}


def classify(raw: dict, expect: str) -> dict:
    if raw.get("status") == "error":
        return raw
    out = dict(raw)
    if raw["tests_run"] == 0:
        out.update(status="error", reason="no tests collected")
    elif raw.get("expected_failures") or raw.get("unexpected_successes"):
        out.update(status="error", reason="remove @expectedFailure: a reproducer must fail plainly")
    elif raw["skipped"]:
        out.update(status="error", reason="skipped tests are not evidence: remove the skips")
    elif raw["errors"]:
        out.update(status="error", reason="a test raised something other than an assertion failure")
    elif expect == "fail":
        if not raw["failures"]:
            out.update(status="refuted", reason="every test passed: the claimed behavior did not occur")
        elif len(raw["failures"]) < raw["tests_run"]:
            out.update(status="error", reason="mixed result: some reproducer tests passed")
        else:
            out.update(status="reproduced")
    else:
        if raw["failures"]:
            out.update(status="fix_failed", reason="the patched copy still fails an assertion")
        else:
            out.update(status="fix_checked")
    return out


def run_test(test: Path, timeout: int, expect: str) -> dict:
    raw = _run_child(["-c", _TEST_CHILD, str(test)], timeout, test.parent)
    result = classify(raw, expect)
    result["test"] = str(test)
    result["command"] = f"python3 {HERE / 'run_repro.py'} {test}"
    return result


_CONFORMANCE_CHILD = r"""
import importlib.util, json, random, sys
from pathlib import Path
scripts, adapter_path, model_path, runs, length, seed = sys.argv[1:7]
sys.path.insert(0, scripts)
from systemic_model import load_model, initial_state, step, describe
spec = importlib.util.spec_from_file_location("systemic_adapter", adapter_path)
adapter = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(Path(adapter_path).resolve().parent))
spec.loader.exec_module(adapter)
model = load_model(model_path)
alphabet = model.alphabet()
rng = random.Random(int(seed))

def real_outcome(system, action):
    try:
        out = adapter.apply(system, dict(action))
    except Exception as exc:  # the real code rejected the step
        return "rejected", type(exc).__name__
    return (out or "applied"), None

def normalize(obs):
    effects = {k: v for k, v in (obs.get("effects") or {}).items() if v}
    return {"status": obs.get("status"), "effects": effects}

shortest = None
for run in range(int(runs)):
    seq = [rng.choice(alphabet) for _ in range(int(length))]
    system = adapter.make()
    state = initial_state(model)
    trace = []
    for action in seq:
        result = step(model, state, action)
        state = result.state
        outcome, exc = real_outcome(system, action)
        expected = state.observe()
        observed = getattr(adapter, "OBSERVED_EFFECTS", None)
        if observed is not None:
            expected["effects"] = {k: v for k, v in expected["effects"].items() if k in observed}
        actual = normalize(adapter.observe(system))
        trace.append({"step": describe(action), "model": result.outcome, "code": outcome})
        if outcome != result.outcome or actual != expected:
            if shortest is None or len(trace) < len(shortest["prefix"]):
                shortest = {"run": run, "prefix": trace, "model_state": expected,
                            "code_state": actual, "code_exception": exc}
            break
print("__SYSTEMIC_JSON__" + json.dumps({"runs": int(runs), "length": int(length),
      "seed": int(seed), "divergence": shortest}))
"""


def run_conformance(adapter: Path, model: Path, runs: int, length: int, seed: int, timeout: int) -> dict:
    raw = _run_child(
        ["-c", _CONFORMANCE_CHILD, str(HERE), str(adapter), str(model), str(runs), str(length), str(seed)],
        timeout,
        adapter.parent,
    )
    if raw.get("status") == "error":
        return raw
    raw["status"] = "divergent" if raw["divergence"] else "conformant"
    raw["adapter"] = str(adapter)
    raw["model"] = str(model)
    return raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("test", nargs="?", help="unittest file to run")
    parser.add_argument("--expect", choices=("fail", "pass"), default="fail")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--conformance", metavar="ADAPTER", help="adapter file driving the real code")
    parser.add_argument("--model", help="formal model for --conformance")
    parser.add_argument("--runs", type=int, default=200)
    parser.add_argument("--length", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    if args.conformance:
        if not args.model:
            parser.error("--conformance needs --model")
        result = run_conformance(
            Path(args.conformance).resolve(), Path(args.model).resolve(),
            args.runs, args.length, args.seed, args.timeout,
        )
    elif args.test:
        result = run_test(Path(args.test).resolve(), args.timeout, args.expect)
    else:
        parser.error("give a test file or --conformance")
    print(json.dumps(result, indent=2))
    return 0 if result.get("status") != "error" else 1


if __name__ == "__main__":
    sys.exit(main())
