"""Contract test suite for HealthProvider implementations."""

from __future__ import annotations

import pytest

from spark.common.clock import SystemClock
from spark.common.units import Bytes, Millis
from spark.interfaces.health import HealthProvider, ProbeKind, Status
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink


@pytest.fixture
def memory_provider() -> HealthProvider:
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


async def test_health_provider_probe_contract(memory_provider: HealthProvider) -> None:
    assert memory_provider.component_id != ""

    probe_result = await memory_provider.probe(ProbeKind.READINESS)
    assert probe_result.status in (Status.OK, Status.DEGRADED, Status.FAILING)
