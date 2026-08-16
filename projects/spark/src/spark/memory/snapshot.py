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
from typing import Any, Final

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

    device_hbm: Mapping[str, Any] | None = None
    """Optional NVML HBM observation attached by the engine SNAPSHOT path.

    Keys when present: ``total_bytes``, ``used_bytes``, ``free_bytes``, ``provenance``.
    Observability only — never feed into an allocator. ``None`` means the engine did not
    measure (static probe / no GPU), not that HBM is zero.
    """

    @property
    def headroom(self) -> Bytes:
        return Bytes(max(0, int(self.allocatable) - int(self.outstanding)))

    @property
    def utilisation(self) -> float:
        """Against allocatable, not total. Measuring against total would report 90 % as
        comfortable when the remaining 10 % is the reserve that is never handed out."""
        return int(self.outstanding) / int(self.allocatable) if self.allocatable else 0.0

    def to_wire(self) -> dict[str, Any]:
        """JSON-safe ledger view for the engine↔gateway SNAPSHOT frame.

        Observability only — never feed this into an allocator.
        """
        body: dict[str, Any] = {
            "total": int(self.total),
            "reserve": int(self.reserve),
            "allocatable": int(self.allocatable),
            "outstanding": int(self.outstanding),
            "leases": int(self.leases),
            "tenants": int(self.tenants),
            "oldest_lease_age_ms": int(self.oldest_lease_age),
            "captured_at_ns": int(self.captured_at_ns),
            "pools": {
                (name.value if hasattr(name, "value") else str(name)): {
                    "ceiling": int(usage.ceiling),
                    "outstanding": int(usage.outstanding),
                    "leases": int(usage.leases),
                }
                for name, usage in self.pools.items()
            },
        }
        if self.device_hbm is not None:
            body["device_hbm"] = dict(self.device_hbm)
        return body

    @classmethod
    def from_wire(cls, payload: Mapping[str, Any]) -> MemorySnapshot:
        """Rebuild a snapshot from a SNAPSHOT frame payload. Fail closed on bad shape."""
        raw_pools = payload.get("pools")
        if not isinstance(raw_pools, Mapping):
            raise ValueError("snapshot wire payload missing pools")
        pools: dict[PoolId, PoolUsage] = {}
        for key, raw in raw_pools.items():
            if not isinstance(raw, Mapping):
                raise ValueError(f"snapshot pool {key!r} is not an object")
            pool = PoolId(str(key))
            pools[pool] = PoolUsage(
                pool=pool,
                ceiling=Bytes(int(raw["ceiling"])),
                outstanding=Bytes(int(raw["outstanding"])),
                leases=int(raw["leases"]),
            )
        raw_hbm = payload.get("device_hbm")
        device_hbm: Mapping[str, Any] | None
        if raw_hbm is None:
            device_hbm = None
        elif isinstance(raw_hbm, Mapping):
            device_hbm = dict(raw_hbm)
        else:
            raise ValueError("snapshot device_hbm must be an object when present")
        return cls(
            total=Bytes(int(payload["total"])),
            reserve=Bytes(int(payload["reserve"])),
            allocatable=Bytes(int(payload["allocatable"])),
            outstanding=Bytes(int(payload["outstanding"])),
            pools=pools,
            leases=int(payload["leases"]),
            tenants=int(payload["tenants"]),
            oldest_lease_age=Millis(int(payload["oldest_lease_age_ms"])),
            captured_at_ns=Nanos(int(payload["captured_at_ns"])),
            device_hbm=device_hbm,
        )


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
