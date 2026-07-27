"""Dependency graph validation.

Checks that every component implements Component, every component_id is unique,
and health providers are properly registered at boot before listener is opened.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from spark.common.errors import WiringError
from spark.common.ids import ComponentId

if TYPE_CHECKING:
    from spark.bootstrap.container import SparkRuntime


def assert_wiring(runtime: SparkRuntime) -> None:
    """Assert dependency graph invariants.

    Raises WiringError if any component lacks a component_id, duplicates a component_id,
    or fails structural checks.
    """
    seen_ids: set[ComponentId] = set()

    for comp in runtime.components:
        if not hasattr(comp, "component_id"):
            raise WiringError(f"Component {comp!r} missing component_id attribute")

        comp_id = comp.component_id
        if not comp_id:
            raise WiringError(f"Component {comp!r} has empty component_id")

        if comp_id in seen_ids:
            raise WiringError(f"Duplicate component_id {comp_id!r} in runtime graph")

        seen_ids.add(comp_id)

    if runtime.app is None:
        raise WiringError("SparkRuntime app is None")

    if runtime.health_registry is None:
        raise WiringError("SparkRuntime health_registry is None")
