"""Conformance adapter: drives the guarded-elsewhere fixture as the model's
`built` machine (`evals/models/guarded-elsewhere.json`) expects.

`make()` loads a fresh copy of the modules so module-level state (the dedup
set, the refund ledger) does not leak between runs.
"""
import importlib
import itertools
from pathlib import Path
import sys
import types

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "guarded-elsewhere"
_PACKAGES = itertools.count()
ROUTES = {"payment": ("/webhooks/payment", "P"), "refund": ("/webhooks/refund", "R")}
OBSERVED_EFFECTS = {"refund"}  # payments leave no ledger row to count


def make():
    name = f"_systemic_adapter_{next(_PACKAGES)}"
    package = types.ModuleType(name)
    package.__path__ = [str(FIXTURE)]
    sys.modules[name] = package
    mods = {m: importlib.import_module(f"{name}.{m}") for m in ("models", "operations", "webhooks")}
    invoice = mods["models"].Invoice("invoice-1")
    mods["operations"].add_line(invoice, mods["models"].LineItem("SKU", 1, 100))
    return types.SimpleNamespace(invoice=invoice, **mods)


def apply(system, step):
    if step["kind"] == "op":
        getattr(system.operations, step["name"])(system.invoice)
        return None
    path, prefix = ROUTES[step["name"]]
    return system.webhooks.ROUTES[path](system.invoice, {"id": f"{prefix}{step['id']}", "amount": 100})


def observe(system):
    return {"status": system.invoice.status, "effects": {"refund": len(system.webhooks.REFUNDS)}}
