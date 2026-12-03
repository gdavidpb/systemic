#!/usr/bin/env python3
"""Deterministic checks over a formal model (formal/<machine>.model.json).

Usage:
    python3 scripts/check_model.py MODEL.json [--bound K] [--max-states N]

Prints one JSON document to stdout:

- structural: closure, reachability, absorbing non-terminal states, dead
  transitions, the state x operator matrix, terminal exits, and the
  declared-vs-built diff when a `declared` machine is present;
- invariants: for each restricted invariant, `violated` with the minimal
  counterexample sequence, or `holds_up_to_bound` with the bound explored.

The exploration is breadth-first over every sequence of at most K steps
(operators plus event deliveries with small id pools), so the first
counterexample found is a shortest one. It covers duplicated deliveries,
reorderings, a retry after a rejected delivery and a delayed replay. It is a
bounded check, never a proof. Exit status: 0 on a completed run (violations
included), 2 on a malformed model. Standard library only.
"""
from __future__ import annotations

import argparse
from collections import deque
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from systemic_model import (  # noqa: E402
    Machine,
    Model,
    ModelError,
    check_invariant,
    describe,
    initial_state,
    load_model,
    step,
)


def _successors(machine: Machine, status: str) -> set[str]:
    out = set()
    for t in machine.transitions:
        if t.matches(status):
            out.add(t.target if t.target is not None else status)
    return out


def reachable(machine: Machine) -> list[str]:
    seen, queue = {machine.initial}, deque([machine.initial])
    while queue:
        status = queue.popleft()
        for nxt in _successors(machine, status):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return sorted(seen)


def matrix(machine: Machine) -> dict:
    """state -> operator -> target | "same" | "unguarded:<target>" | "rejected"."""
    table = {}
    for status in machine.states:
        row = {}
        for op in machine.operators:
            t = machine.transition_for(op, status)
            if t is None:
                row[op] = "rejected"
            else:
                target = t.target if t.target is not None else "same"
                row[op] = f"unguarded:{target}" if t.sources is None else target
        table[status] = row
    return table


def structural(model: Model) -> dict:
    built = model.built
    states = set(built.states)
    closure = [
        {"operator": t.operator, "writes": t.target, "source": t.source}
        for t in built.transitions
        if t.target is not None and t.target not in states
    ]
    if built.initial not in states:
        closure.append({"operator": "<initial>", "writes": built.initial, "source": ""})
    reach = set(reachable(built))
    unreachable = sorted(states - reach)
    absorbing = sorted(
        s for s in reach & states
        if s not in built.terminal and not (_successors(built, s) - {s})
    )
    dead = [
        {"operator": t.operator, "from": list(t.sources), "source": t.source}
        for t in built.transitions
        if t.sources is not None and not (set(t.sources) & reach)
    ]
    terminal_exits = [
        {"state": s, "operator": t.operator, "to": t.target, "source": t.source}
        for s in built.terminal
        for t in built.transitions
        if t.matches(s) and t.target is not None and t.target != s
    ]
    terminal_effects = [
        {"state": s, "operator": t.operator, "effects": [n for n, _ in t.effects], "source": t.source}
        for s in built.terminal
        for t in built.transitions
        if t.matches(s) and t.effects and (t.target is None or t.target == s)
    ]
    result = {
        "closure_violations": closure,
        "reachable": sorted(reach),
        "unreachable": unreachable,
        "absorbing_nonterminal": absorbing,
        "dead_transitions": dead,
        "terminal_exits": terminal_exits,
        "terminal_effects": terminal_effects,
        "matrix": matrix(built),
    }
    if model.declared is not None:
        result["declared_vs_built"] = diff(model.declared, built)
    return result


def diff(declared: Machine, built: Machine) -> dict:
    def cells(machine: Machine) -> dict:
        out = {}
        for status in machine.states:
            for op in machine.operators:
                t = machine.transition_for(op, status)
                if t is not None:
                    out[(status, op)] = t.target if t.target is not None else status
        return out

    d, b = cells(declared), cells(built)
    return {
        "states_only_declared": sorted(set(declared.states) - set(built.states)),
        "states_only_built": sorted(set(built.states) - set(declared.states)),
        "built_allows_undeclared": [
            {"state": s, "operator": op, "to": b[(s, op)]}
            for (s, op) in sorted(set(b) - set(d))
            if op in declared.operators or s in declared.states
        ],
        "declared_missing_in_built": [
            {"state": s, "operator": op, "to": d[(s, op)]}
            for (s, op) in sorted(set(d) - set(b))
        ],
        "different_target": [
            {"state": s, "operator": op, "declared": d[(s, op)], "built": b[(s, op)]}
            for (s, op) in sorted(set(d) & set(b))
            if d[(s, op)] != b[(s, op)]
        ],
        "terminal_only_declared": sorted(set(declared.terminal) - set(built.terminal)),
        "initial_differs": declared.initial != built.initial,
    }


def explore(model: Model, bound: int, max_states: int) -> tuple[list[dict], int, bool]:
    alphabet = model.alphabet()
    pending = {inv["id"]: inv for inv in model.invariants}
    found: dict[str, dict] = {}
    start = initial_state(model)
    visited = {start}
    queue = deque([(start, [])])
    truncated = False
    while queue and pending:
        state, trace = queue.popleft()
        if len(trace) >= bound:
            continue
        for action in alphabet:
            result = step(model, state, action)
            entry = {
                "step": describe(action),
                "outcome": result.outcome,
                "status": result.state.status,
            }
            new_trace = trace + [entry]
            for inv_id in list(pending):
                message = check_invariant(model, pending[inv_id], state, action, result)
                if message:
                    found[inv_id] = {"message": message, "counterexample": new_trace}
                    del pending[inv_id]
            if result.state not in visited:
                if len(visited) >= max_states:
                    truncated = True
                    continue
                visited.add(result.state)
                queue.append((result.state, new_trace))
    report = []
    for inv in model.invariants:
        if inv["id"] in found:
            report.append({"id": inv["id"], "kind": inv["kind"], "verdict": "violated", **found[inv["id"]]})
        else:
            report.append({
                "id": inv["id"],
                "kind": inv["kind"],
                "verdict": "inconclusive_truncated" if truncated else "holds_up_to_bound",
            })
    return report, len(visited), truncated


def run(model: Model, bound: int = 6, max_states: int = 200_000) -> dict:
    invariants, explored, truncated = explore(model, bound, max_states)
    return {
        "machine": model.name,
        "bound": bound,
        "alphabet": [describe(a) for a in model.alphabet()],
        "explored_states": explored,
        "truncated": truncated,
        "structural": structural(model),
        "invariants": invariants,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("model", help="path to the formal model")
    parser.add_argument("--bound", type=int, default=6, help="maximum sequence length (default 6)")
    parser.add_argument("--max-states", type=int, default=200_000, help="exploration cap (default 200000)")
    args = parser.parse_args(argv)
    try:
        model = load_model(args.model)
    except (ModelError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stdout)
        return 2
    print(json.dumps(run(model, args.bound, args.max_states), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
