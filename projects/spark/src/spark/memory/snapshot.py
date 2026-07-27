"""The observability view of memory — and the reason it is a separate module.

Everything here is what an operator needs and an allocator must never have. Keeping it in
its own file makes the boundary greppable: if a scheduler, a router or an admission rule
ever imports this module, that is visible in one line of a review rather than buried in a
method call, and ``tests/architecture/test_memory_snapshot_is_not_an_input.py`` fails.

Why that matters more than it sounds: the moment a caller can read utilisation, it can
decide for itself, and two callers reading the same figure at the same moment both decide
yes. The number is true and the conclusion is wrong. Reserving through the budget manager
is the only correct way to act on capacity; reading this is the only correct way to
*report* it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from spark.common.units import Bytes, Millis, Nanos
from spark.interfaces.memory import PoolId
from spark.interfaces.metrics import MetricsSink
from spark.observability.metrics import metric_name

TOTAL_GAUGE: Final = metric_name("memory", "total_device_bytes")
RESERVE_GAUGE: Final = metric_name("memory", "reserve_bytes")
CEILING_GAUGE: Final = metric_name("memory", "pool_ceiling_bytes")
OLDEST_LEASE_GAUGE: Final = metric_name("memory", "oldest_lease_seconds")
TENANTS_GAUGE: Final = metric_name("memory", "live_tenants")


@dataclass(frozen=True, slots=True)
class PoolUsage:
    pool: PoolId
    ceiling: Bytes
    outstanding: Bytes
    leases: int

    @property
    def headroom(self) -> Bytes:
        """Never negative. A pool cannot be more than full; if the arithmetic says so,
        the ledger is wrong and clamping keeps the metric readable while it is fixed."""
        return Bytes(max(0, int(self.ceiling) - int(self.outstanding)))

    @property
    def utilisation(self) -> float:
        return int(self.outstanding) / int(self.ceiling) if self.ceiling else 0.0


@dataclass(frozen=True, slots=True)
class MemorySnapshot:
    """A moment, not a subscription. Nothing derived from it stays true for long."""

    total: Bytes
    reserve: Bytes
    allocatable: Bytes
    outstanding: Bytes
    pools: Mapping[PoolId, PoolUsage]
    leases: int
    tenants: int
    """A count, never the identities. The count is capacity information; the list would be
    a record of who used the machine."""

    oldest_lease_age: Millis
    captured_at_ns: Nanos

    @property
    def headroom(self) -> Bytes:
        return Bytes(max(0, int(self.allocatable) - int(self.outstanding)))

    @property
    def utilisation(self) -> float:
        """Against allocatable, not total. Measuring against total would report 90 % as
        comfortable when the remaining 10 % is the reserve that is never handed out."""
        return int(self.outstanding) / int(self.allocatable) if self.allocatable else 0.0


def publish(snapshot: MemorySnapshot, metrics: MetricsSink) -> None:
    """Publish the device's shape and the two figures nothing else emits.

    Outstanding bytes, live leases and utilisation are already published by the budget
    manager on every mutation, which is strictly better than sampling them here. What is
    left is the configured shape of the device — without which the others cannot be read
    — plus the oldest-lease age and the live-tenant count, which only a snapshot knows.

    ``oldest_lease_seconds`` is the leak detector. A lease renewed forever and never
    released looks identical to healthy load in every other metric; here it shows up as a
    floor that rises and never comes back down.
    """
    metrics.gauge(TOTAL_GAUGE, {}).set(int(snapshot.total))
    metrics.gauge(RESERVE_GAUGE, {}).set(int(snapshot.reserve))
    metrics.gauge(OLDEST_LEASE_GAUGE, {}).set(int(snapshot.oldest_lease_age) / 1000)
    metrics.gauge(TENANTS_GAUGE, {}).set(snapshot.tenants)
    for pool, usage in snapshot.pools.items():
        metrics.gauge(CEILING_GAUGE, {"pool": pool.value}).set(int(usage.ceiling))
