"""Capability DTOs (P4-M3). No model digests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

LatencyClass = Literal["realtime", "interactive", "batch"]


@dataclass(frozen=True, slots=True)
class PlanConstraints:
    """Constraints attached to a CapabilityPlan (design §6 / spec §8)."""

    max_tokens: int | None = None
    latency_class: LatencyClass | None = None
    citation_required: bool = False
    moat_required: bool = False


@dataclass(frozen=True, slots=True)
class Capability:
    """One declarative capability record from the catalog."""

    capability_id: str
    requires: tuple[str, ...]
    provides: tuple[str, ...]
    constraints: PlanConstraints
    degrade_to: tuple[str, ...]
    products: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityPlan:
    """Unordered capability set + constraints after product filtering."""

    capability_ids: frozenset[str]
    constraints: PlanConstraints
    forbidden_removed: tuple[str, ...]
    flags_applied: tuple[str, ...]
    registry_version: str
