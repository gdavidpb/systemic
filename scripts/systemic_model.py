"""Shared model loader and simulator for the systemic scripts.

The model is the `built` (and optionally `declared`) conceptual machine that
the skill extracts in F2, written as JSON (formal/<machine>.model.json). See
`references/execution.md` for the schema. Standard library only.

Semantics, kept deliberately small:

- A system state is: the current status, a counter per named effect, a
  counter per (effect, event id), the set of event ids marked as seen, and
  the set of event ids whose delivery was applied at least once.
- A step is either a direct operator call or the delivery of an event with an
  id. An operator applies through the first transition whose `from` contains
  the current status (`"*"` means any status); if none matches, the step is
  `rejected` and nothing changes (except a dedup mark written before
  success).
- Events carry a dedup policy: `none`, `mark_after_success` or
  `mark_before_success`. A seen id makes the delivery a `duplicate`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path

SCHEMA = "systemic-model/1"
DEDUP_POLICIES = {"none", "mark_after_success", "mark_before_success"}
INVARIANT_KINDS = {
    "effect_once_per_event",
    "effect_balance",
    "retry_applies_after_failure",
    "effect_forbidden_from",
}


class ModelError(ValueError):
    """The model file does not follow the schema."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ModelError(message)


@dataclass(frozen=True)
class Transition:
    operator: str
    sources: tuple[str, ...] | None  # None means any status ("*")
    target: str | None  # None means the status does not change
    effects: tuple[tuple[str, int], ...] = ()
    guard: str = ""
    source: str = ""

    def matches(self, status: str) -> bool:
        return self.sources is None or status in self.sources


@dataclass(frozen=True)
class Event:
    name: str
    operator: str
    dedup: str = "none"


@dataclass(frozen=True)
class Machine:
    states: tuple[str, ...]
    initial: str
    terminal: tuple[str, ...]
    transitions: tuple[Transition, ...]

    @property
    def operators(self) -> tuple[str, ...]:
        seen: list[str] = []
        for t in self.transitions:
            if t.operator not in seen:
                seen.append(t.operator)
        return tuple(seen)

    def transition_for(self, operator: str, status: str) -> Transition | None:
        for t in self.transitions:
            if t.operator == operator and t.matches(status):
                return t
        return None


@dataclass(frozen=True)
class Model:
    name: str
    built: Machine
    declared: Machine | None
    events: tuple[Event, ...]
    invariants: tuple[dict, ...]
    ids_per_event: int = 2

    def event(self, name: str) -> Event:
        for e in self.events:
            if e.name == name:
                return e
        raise KeyError(name)

    @property
    def effects(self) -> tuple[str, ...]:
        names: list[str] = []
        for t in self.built.transitions:
            for effect, _ in t.effects:
                if effect not in names:
                    names.append(effect)
        return tuple(names)

    def alphabet(self) -> list[dict]:
        """Every step the bounded exploration may take."""
        bound_ops = {e.operator for e in self.events}
        steps = [
            {"kind": "op", "name": op}
            for op in self.built.operators
            if op not in bound_ops
        ]
        for e in self.events:
            for i in range(1, self.ids_per_event + 1):
                steps.append({"kind": "event", "name": e.name, "id": i})
        return steps


def _machine(raw: dict, where: str) -> Machine:
    _require(isinstance(raw, dict), f"{where} must be an object")
    states = raw.get("states")
    _require(
        isinstance(states, list) and states and all(isinstance(s, str) for s in states),
        f"{where}.states must be a non-empty list of strings",
    )
    initial = raw.get("initial")
    _require(isinstance(initial, str), f"{where}.initial must be a string")
    terminal = raw.get("terminal", [])
    _require(isinstance(terminal, list), f"{where}.terminal must be a list")
    transitions = []
    for n, t in enumerate(raw.get("transitions", [])):
        tw = f"{where}.transitions[{n}]"
        _require(isinstance(t.get("operator"), str), f"{tw}.operator must be a string")
        sources = t.get("from", "*")
        if sources != "*":
            if isinstance(sources, str):
                sources = [sources]
            _require(
                isinstance(sources, list) and all(isinstance(s, str) for s in sources),
                f'{tw}.from must be "*", a status or a list of statuses',
            )
        target = t.get("to")
        _require(target is None or isinstance(target, str), f"{tw}.to must be a string or null")
        effects = []
        for e in t.get("effects", []):
            if isinstance(e, str):
                effects.append((e, 1))
            else:
                _require(
                    isinstance(e, dict) and isinstance(e.get("name"), str),
                    f"{tw}.effects entries must be names or {{name, delta}}",
                )
                effects.append((e["name"], int(e.get("delta", 1))))
        transitions.append(
            Transition(
                operator=t["operator"],
                sources=None if sources == "*" else tuple(sources),
                target=target,
                effects=tuple(effects),
                guard=str(t.get("guard", "")),
                source=str(t.get("source", "")),
            )
        )
    return Machine(tuple(states), initial, tuple(terminal), tuple(transitions))


def _check_disjoint(machine: Machine, where: str) -> None:
    """Transitions of one operator must not overlap: the simulator applies the
    first match, so an overlapping one would be silently unreachable. Model a
    data-dependent branch as two operators instead."""
    by_op: dict[str, list[Transition]] = {}
    for t in machine.transitions:
        by_op.setdefault(t.operator, []).append(t)
    for op, ts in by_op.items():
        for a in range(len(ts)):
            for b in range(a + 1, len(ts)):
                x, y = ts[a].sources, ts[b].sources
                overlap = x is None or y is None or set(x) & set(y)
                _require(
                    not overlap,
                    f"{where}: transitions of {op!r} overlap on their `from` states; "
                    "model a data-dependent branch as separate operators",
                )


def load_model(path: str | Path) -> Model:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ModelError(f"invalid JSON: {exc}") from exc
    return parse_model(raw)


def parse_model(raw: dict) -> Model:
    _require(isinstance(raw, dict), "the model must be a JSON object")
    _require(raw.get("schema") == SCHEMA, f'"schema" must be "{SCHEMA}"')
    built = _machine(raw.get("built"), "built")
    declared = _machine(raw["declared"], "declared") if raw.get("declared") else None
    events = []
    for n, e in enumerate(raw.get("events", [])):
        _require(
            isinstance(e.get("name"), str) and isinstance(e.get("operator"), str),
            f"events[{n}] needs name and operator",
        )
        dedup = e.get("dedup", "none")
        _require(dedup in DEDUP_POLICIES, f"events[{n}].dedup must be one of {sorted(DEDUP_POLICIES)}")
        _require(
            e["operator"] in {t.operator for t in built.transitions},
            f"events[{n}].operator {e['operator']!r} has no built transition",
        )
        events.append(Event(e["name"], e["operator"], dedup))
    operators = [e.operator for e in events]
    for op in set(operators):
        _require(
            operators.count(op) == 1,
            f"operator {op!r} is bound to more than one event; give each event its own operator",
        )
    _check_disjoint(built, "built")
    if declared is not None:
        _check_disjoint(declared, "declared")
    effects = {name for t in built.transitions for name, _ in t.effects}
    event_names = {e.name for e in events}
    known_states = set(built.states) | {
        t.target for t in built.transitions if t.target is not None
    }
    invariants = []
    seen_ids = set()
    for n, inv in enumerate(raw.get("invariants", [])):
        iw = f"invariants[{n}]"
        _require(isinstance(inv.get("id"), str), f"{iw}.id must be a string")
        _require(inv["id"] not in seen_ids, f"{iw}.id {inv['id']!r} is repeated")
        seen_ids.add(inv["id"])
        kind = inv.get("kind")
        _require(kind in INVARIANT_KINDS, f"{iw}.kind must be one of {sorted(INVARIANT_KINDS)}")
        if kind in ("effect_once_per_event", "effect_forbidden_from"):
            _require(inv.get("effect") in effects, f"{iw}.effect must name an effect of a built transition")
        if kind == "effect_forbidden_from":
            frm = inv.get("from")
            _require(
                isinstance(frm, list) and frm and all(x in known_states for x in frm),
                f"{iw}.from must be a non-empty list of known statuses",
            )
        if kind == "retry_applies_after_failure":
            _require(inv.get("event") in event_names, f"{iw}.event must name an event")
        if kind == "effect_balance":
            weights = inv.get("weights")
            _require(
                isinstance(weights, dict) and weights
                and all(k in effects and isinstance(v, int) for k, v in weights.items()),
                f"{iw}.weights must map effects of built transitions to integers",
            )
            _require("min" in inv or "max" in inv, f"{iw} needs min and/or max")
            for bound in ("min", "max"):
                _require(bound not in inv or isinstance(inv[bound], int), f"{iw}.{bound} must be an integer")
        invariants.append(inv)
    ids = raw.get("ids_per_event", 2)
    _require(isinstance(ids, int) and 1 <= ids <= 4, "ids_per_event must be 1..4")
    return Model(
        name=str(raw.get("machine", "machine")),
        built=built,
        declared=declared,
        events=tuple(events),
        invariants=tuple(invariants),
        ids_per_event=ids,
    )


@dataclass(frozen=True)
class State:
    status: str
    effects: tuple[tuple[str, int], ...] = ()
    by_event: tuple[tuple[str, str, int, int], ...] = ()  # (effect, event, id, n)
    seen: frozenset = frozenset()
    applied: frozenset = frozenset()
    failed: frozenset = frozenset()

    def effect(self, name: str) -> int:
        return dict(self.effects).get(name, 0)

    def observe(self) -> dict:
        return {"status": self.status, "effects": {k: v for k, v in self.effects if v}}


def initial_state(model: Model) -> State:
    return State(status=model.built.initial)


def _bump(pairs, key, delta):
    d = dict(pairs)
    d[key] = d.get(key, 0) + delta
    return tuple(sorted(d.items()))


@dataclass
class StepResult:
    state: State
    outcome: str  # applied | rejected | duplicate
    transition: Transition | None = None
    status_before: str = ""
    effects: list = field(default_factory=list)


def step(model: Model, state: State, action: dict) -> StepResult:
    before = state.status
    if action["kind"] == "op":
        t = model.built.transition_for(action["name"], state.status)
        if t is None:
            return StepResult(state, "rejected", None, before)
        return _apply(state, t, None, before)
    event = model.event(action["name"])
    key = (event.name, action["id"])
    if key in state.seen:
        return StepResult(state, "duplicate", None, before)
    if event.dedup == "mark_before_success":
        state = _replace(state, seen=state.seen | {key})
    t = model.built.transition_for(event.operator, state.status)
    if t is None:
        return StepResult(_replace(state, failed=state.failed | {key}), "rejected", None, before)
    result = _apply(state, t, key, before)
    new = result.state
    if event.dedup == "mark_after_success":
        new = _replace(new, seen=new.seen | {key})
    result.state = _replace(new, applied=new.applied | {key})
    return result


def _replace(state: State, **changes) -> State:
    values = {
        "status": state.status,
        "effects": state.effects,
        "by_event": state.by_event,
        "seen": state.seen,
        "applied": state.applied,
        "failed": state.failed,
    }
    values.update(changes)
    return State(**values)


def _apply(state: State, t: Transition, key, before: str) -> StepResult:
    effects = state.effects
    by_event = dict(((e, ev, i), n) for e, ev, i, n in state.by_event)
    for name, delta in t.effects:
        effects = _bump(effects, name, delta)
        if key is not None:
            k = (name, key[0], key[1])
            by_event[k] = by_event.get(k, 0) + 1
    new = _replace(
        state,
        status=t.target if t.target is not None else state.status,
        effects=effects,
        by_event=tuple(sorted((e, ev, i, n) for (e, ev, i), n in by_event.items())),
    )
    return StepResult(new, "applied", t, before, list(t.effects))


def describe(action: dict) -> str:
    if action["kind"] == "op":
        return action["name"]
    return f"{action['name']}#{action['id']}"


def check_invariant(model: Model, inv: dict, before: State, action: dict, result: StepResult) -> str | None:
    """Return a violation message, or None if the invariant holds after this step."""
    kind = inv["kind"]
    after = result.state
    if kind == "effect_once_per_event":
        for effect, event, i, n in after.by_event:
            if effect == inv["effect"] and n > 1:
                return f"effect {effect!r} applied {n} times for {event}#{i}"
    elif kind == "effect_balance":
        total = sum(w * after.effect(name) for name, w in inv["weights"].items())
        if "min" in inv and total < inv["min"]:
            return f"weighted effect balance {total} < min {inv['min']}"
        if "max" in inv and total > inv["max"]:
            return f"weighted effect balance {total} > max {inv['max']}"
    elif kind == "retry_applies_after_failure":
        if action["kind"] == "event" and action["name"] == inv["event"] and result.outcome == "duplicate":
            key = (action["name"], action["id"])
            event = model.event(action["name"])
            guard_holds = model.built.transition_for(event.operator, before.status) is not None
            if key in before.failed and key not in before.applied and guard_holds:
                return (
                    f"{describe(action)} was rejected earlier and is now dropped as a "
                    f"duplicate although {before.status!r} accepts it"
                )
    elif kind == "effect_forbidden_from":
        if result.outcome == "applied" and result.status_before in inv["from"]:
            for name, _ in result.effects:
                if name == inv["effect"]:
                    return f"effect {name!r} applied from forbidden status {result.status_before!r}"
    return None
