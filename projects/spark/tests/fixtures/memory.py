"""Builders for the memory tests.

The policy here is a scaled-down version of the production one — small enough that a test
can state "reserve half the pool" as a literal, and proportioned the same way so that a
rule which holds at 4 KB holds at 48 GiB.
"""

from __future__ import annotations

from typing import Final

from spark.common.clock import Clock, FakeClock
from spark.common.context import WorkloadClass
from spark.common.ids import TenantId
from spark.common.units import Bytes, Millis, kib
from spark.interfaces.memory import PoolId, ReservationRequest
from spark.interfaces.metrics import MetricsSink
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink

TENANT_A: Final = TenantId("tenant-a")
TENANT_B: Final = TenantId("tenant-b")

TOTAL: Final = kib(100)
RESERVE: Final = kib(10)
KV_POOL: Final = kib(40)
ALLOCATABLE: Final = Bytes(int(TOTAL) - int(RESERVE))
LEASE_TTL: Final = Millis(1_000)


def policy(
    *,
    total: Bytes = TOTAL,
    reserve: Bytes = RESERVE,
    kv_pool: Bytes = KV_POOL,
    ttl: Millis = LEASE_TTL,
    max_leases: int = 8,
    overrun_pct: float = 5.0,
    tenant_share_pct: float = 100.0,
    weights_pool: Bytes | None = None,
    activation_pool: Bytes | None = None,
) -> BudgetPolicy:
    """The default deliberately disables the tenant quota.

    Production runs at 60 %, but leaving it on here would make every pool-level test also a
    tenant-level test: a single-tenant fixture filling the KV pool would be refused by the
    share cap and never reach the rule under examination. The quota has its own tests,
    which set the share explicitly.

    The weights and activation ceilings default to ``None`` for the same reason: undeclared
    means "bounded by the device", so a test about the KV rules is not also a test about
    the weights ceiling. The ceilings have their own tests, which set them explicitly.
    """
    return BudgetPolicy(
        total_device_bytes=total,
        reserve_bytes=reserve,
        kv_pool_bytes=kv_pool,
        lease_ttl=ttl,
        max_leases=max_leases,
        overrun_tolerance_pct=overrun_pct,
        max_tenant_share_pct=tenant_share_pct,
        weights_pool_bytes=weights_pool,
        activation_pool_bytes=activation_pool,
    )


def manager(
    *,
    budget: BudgetPolicy | None = None,
    clock: Clock | None = None,
    metrics: MetricsSink | None = None,
    sweep_interval: Millis | None = None,
) -> InMemoryBudgetManager:
    return InMemoryBudgetManager(
        budget if budget is not None else policy(),
        clock if clock is not None else FakeClock(),
        metrics if metrics is not None else NullMetricsSink(),
        sweep_interval=sweep_interval,
    )


def ask(
    amount: Bytes,
    *,
    tenant: TenantId = TENANT_A,
    pool: PoolId = PoolId.KV,
    workload: WorkloadClass = WorkloadClass.INTERACTIVE,
    ttl: Millis = LEASE_TTL,
) -> ReservationRequest:
    return ReservationRequest(
        tenant=tenant, pool=pool, requested=amount, workload=workload, ttl=ttl
    )
