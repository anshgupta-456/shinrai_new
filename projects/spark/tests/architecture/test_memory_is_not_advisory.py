"""The single most important invariant in the memory design, made mechanical.

The feasibility review's finding B1 was that the original GPU resource manager was an
**advisory ledger**: callers could read how much memory was free and then allocate on
their own judgement. That is unenforceable for a reason that has nothing to do with the
quality of the ledger — the number is true when it is read and false by the time it is
acted on, and two callers reading "8 GB free" at the same moment both proceed.

The fix is a shape, not a rule: there is no way to ask. This file fails if a way appears.
A comment saying "do not add free_bytes()" is a comment; a test is a decision.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final, get_type_hints

import spark
from spark.interfaces.memory import KVBudget, MemoryBudgetManager
from spark.memory.budget import InMemoryBudgetManager

QUERY_VERBS: Final = ("free", "available", "capacity", "headroom", "utilisation", "usage")
"""Words that describe *reading* capacity. Any of them on the Protocol would let a caller
decide for itself, which is the defect the Protocol exists to prevent."""

DECIDING_MODULES: Final = ("scheduler", "models", "plugins")
"""Modules that act on capacity. They must reserve, not read.

`gateway` is absent on purpose: an admin endpoint reporting utilisation to an operator is
the intended consumer of a snapshot, and it makes no allocation decisions.
"""


def _protocol_methods(protocol: type) -> frozenset[str]:
    return frozenset(
        name
        for name in vars(protocol)
        if not name.startswith("_") and callable(vars(protocol)[name])
    )


def test_the_budget_protocol_offers_no_way_to_read_free_memory() -> None:
    offenders = sorted(
        name
        for name in _protocol_methods(MemoryBudgetManager)
        if any(verb in name for verb in QUERY_VERBS)
    )

    assert offenders == [], (
        f"{offenders} would make the budget manager advisory: a caller that can read "
        "capacity can decide for itself, and two callers reading the same figure at the "
        "same moment both decide yes"
    )


def test_the_budget_protocol_is_exactly_the_four_verbs_of_custody() -> None:
    # Ask, reconcile, hand back, keep. Anything else is either a query or a second
    # authority, and there is only one authority on device memory.
    assert _protocol_methods(MemoryBudgetManager) == {"try_reserve", "commit", "release", "renew"}


def test_the_kv_protocol_offers_no_way_to_read_free_blocks() -> None:
    offenders = sorted(
        name for name in _protocol_methods(KVBudget) if any(v in name for v in QUERY_VERBS)
    )

    assert offenders == []


def test_the_snapshot_is_not_reachable_through_the_protocol() -> None:
    # It exists on the implementation, which is what an admin surface holds a reference to
    # only because `bootstrap` chose to give it one. Nothing that receives the Protocol can
    # get at it.
    assert hasattr(InMemoryBudgetManager, "snapshot")
    assert "snapshot" not in _protocol_methods(MemoryBudgetManager)


def test_every_reservation_outcome_names_a_machine_readable_reason() -> None:
    # A denial the desktop cannot classify becomes a spinner that never resolves, or a
    # retry loop against a request that will never fit.
    hints = get_type_hints(MemoryBudgetManager.try_reserve)

    assert "Denial" in str(hints["return"])


def _imports(module: Path) -> frozenset[str]:
    tree = ast.parse(module.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return frozenset(found)


def test_no_deciding_module_reads_the_snapshot() -> None:
    root = Path(next(iter(spark.__path__)))
    offenders = [
        str(path.relative_to(root))
        for name in DECIDING_MODULES
        for path in (root / name).rglob("*.py")
        if "spark.memory.snapshot" in _imports(path)
    ]

    assert offenders == [], (
        f"{offenders} import the snapshot. Reading utilisation and then acting on it is "
        "the advisory-ledger defect; reserve through the budget manager instead"
    )
