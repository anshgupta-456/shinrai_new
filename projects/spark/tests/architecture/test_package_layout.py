"""The approved package layout, as a contract import-linter cannot express.

import-linter constrains the edges *between* layers. It says nothing about a layer
being deleted, or a thirteenth one appearing. This test fails in both cases, so the
design document has to be updated before the tree diverges from it.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import spark

# docs/implementation/spark-runtime-phase1.md §3. `hostguard` stands in for that
# document's `platform`, renamed so that no module in this tree reads like the
# standard-library one.
APPROVED_LAYERS = frozenset(
    {
        "bootstrap",
        "common",
        "config",
        "gateway",
        "health",
        "hostguard",
        "interfaces",
        "memory",
        "models",
        "observability",
        "plugins",
        "scheduler",
    }
)


def _subpackages(root: Path) -> frozenset[str]:
    return frozenset(
        child.name
        for child in root.iterdir()
        if child.is_dir() and (child / "__init__.py").is_file()
    )


def test_top_level_packages_match_the_approved_layout() -> None:
    root = Path(next(iter(spark.__path__)))
    assert _subpackages(root) == APPROVED_LAYERS


def test_every_layer_states_its_responsibility() -> None:
    """A package whose purpose is not written down acquires a second purpose."""
    undocumented = [
        name
        for name in sorted(APPROVED_LAYERS)
        if len((importlib.import_module(f"spark.{name}").__doc__ or "").strip()) < 40
    ]
    assert undocumented == []
