"""Contract test suite for MemoryBudgetManager implementations."""

from __future__ import annotations

import pytest

from spark.common.clock import SystemClock
from spark.common.context import WorkloadClass
from spark.common.ids import TenantId
from spark.common.result import Err, Ok
from spark.common.units import Bytes, Millis
from spark.interfaces.memory import PoolId, ReservationRequest
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink


@pytest.fixture
def manager() -> InMemoryBudgetManager:
    clock = SystemClock()
    metrics = NullMetricsSink()
    policy = BudgetPolicy(
        total_device_bytes=Bytes(16 * 1024 * 1024 * 1024),
        reserve_bytes=Bytes(2 * 1024 * 1024 * 1024),
        kv_pool_bytes=Bytes(10 * 1024 * 1024 * 1024),
        lease_ttl=Millis(60_000),
        max_leases=100,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=60.0,
    )
    return InMemoryBudgetManager(policy, clock, metrics)


async def test_reserve_commit_release_lifecycle(manager: InMemoryBudgetManager) -> None:
    req = ReservationRequest(
        tenant=TenantId("t1"),
        pool=PoolId.KV,
        requested=Bytes(1024 * 1024),
        workload=WorkloadClass.INTERACTIVE,
        ttl=Millis(60_000),
    )

    res_outcome = await manager.try_reserve(req)
    assert isinstance(res_outcome, Ok)
    reservation = res_outcome.value
    assert reservation.lease is not None

    commit_outcome = await manager.commit(reservation.lease, Bytes(1024 * 1024))
    assert isinstance(commit_outcome, Ok)

    await manager.release(reservation.lease, zeroize=False)


async def test_stale_fence_rejection(manager: InMemoryBudgetManager) -> None:
    req = ReservationRequest(
        tenant=TenantId("t1"),
        pool=PoolId.KV,
        requested=Bytes(1024 * 1024),
        workload=WorkloadClass.INTERACTIVE,
        ttl=Millis(60_000),
    )

    res_outcome = await manager.try_reserve(req)
    assert isinstance(res_outcome, Ok)
    lease = res_outcome.value.lease

    await manager.release(lease, zeroize=False)
    stale_commit = await manager.commit(lease, Bytes(1024 * 1024))
    assert isinstance(stale_commit, Err)
