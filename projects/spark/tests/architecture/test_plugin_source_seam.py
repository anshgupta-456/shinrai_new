"""S3-M10 — the seam that makes a second plugin source a class rather than a rewrite.

Phase 1 §Q3 promised: *"OCI pull becomes a second `PluginSource` implementation in Phase 5. …
Phase 5 adds a class and changes one line of `bootstrap/container.py`."*

That promise is only keepable if nothing above the source names a concrete one. It was **not**
true when S3-M10 started — `PluginRegistry.__init__` was annotated `FilesystemPluginSource` —
which is the same "seam declared but not consumed" pattern the architecture revision names
repeatedly. These tests are what stop it reverting.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path
from typing import Final

import pytest

import spark
from spark.interfaces.plugin import PluginSource
from spark.models.registry import FilesystemPluginSource, PluginRegistry
from spark.models.sources.oci import OciPluginSource

_CONCRETE_SOURCES: Final = ("FilesystemPluginSource", "OciPluginSource")

_MAY_NAME_A_CONCRETE_SOURCE: Final = frozenset(
    {
        "models/registry.py",  # defines one
        "models/sources/oci.py",  # defines the other
        "models/sources/__init__.py",  # re-exports it
        "bootstrap/container.py",  # the composition root — the one place that may choose
    }
)


@pytest.mark.parametrize("source_type", [FilesystemPluginSource, OciPluginSource])
def test_both_sources_satisfy_the_protocol(source_type: type) -> None:
    """Structurally, not by inheritance — neither source subclasses anything.

    Checked by member presence rather than `isinstance`, because `PluginSource` is not
    `runtime_checkable` and making it so to satisfy a test would weaken an interface to suit
    its own assertion. mypy enforces the real conformance; this catches a method being renamed
    or dropped on one implementation only.
    """
    instance = source_type(Path())

    for method in ("discover", "read_manifest", "read_signature"):
        assert callable(getattr(instance, method, None)), f"{source_type.__name__}.{method}"

    for method in ("read_manifest", "read_signature"):
        parameters = list(inspect.signature(getattr(instance, method)).parameters)
        assert parameters == ["ref"], f"{source_type.__name__}.{method}{parameters}"


def test_the_registry_depends_on_the_protocol_not_on_a_concrete_source() -> None:
    """**The regression that was actually present when this milestone began.**

    `PluginRegistry.__init__` was annotated `source: FilesystemPluginSource`. Passing an OCI
    source was a type error, so Phase 1 §Q3's "one line" was never achievable without also
    touching the registry — the abstraction was declared in `interfaces` and not used by its
    only consumer.
    """
    annotation = inspect.signature(PluginRegistry.__init__).parameters["source"].annotation

    assert annotation in (PluginSource, "PluginSource"), (
        f"PluginRegistry.__init__ takes {annotation!r}; it must take the protocol, or adding a "
        "source stops being a class and becomes a change to the registry"
    )


def test_no_module_outside_the_composition_root_names_a_concrete_source() -> None:
    """Choosing a source is a deployment decision, so exactly one module may make it.

    Anywhere else, naming a concrete source is a module deciding where models come from — which
    is how a second source becomes reachable only from the code paths someone remembered.
    """
    root = Path(next(iter(spark.__path__)))
    offenders: list[str] = []

    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(root).as_posix()
        if relative in _MAY_NAME_A_CONCRETE_SOURCE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{relative}:{node.lineno} names {node.id}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and node.id in _CONCRETE_SOURCES
        )

    assert offenders == [], "only the composition root may choose a plugin source: " + "; ".join(
        offenders
    )
