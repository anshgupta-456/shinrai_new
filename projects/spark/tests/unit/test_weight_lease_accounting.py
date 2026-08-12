"""WEIGHTS lease renewal / rebind — closes weights_committed_bytes=0 while READY."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from spark.common.units import Bytes, Millis, Nanos
from spark.interfaces.engine import EngineState
from spark.interfaces.memory import PoolId
from spark.interfaces.model_manager import ResidencyState
from spark.memory.snapshot import MemorySnapshot, PoolUsage
from spark.models.manager import ManagerPolicy
from spark.observability.status_report import StatusSources, build_status_report
from tests.unit.test_models_manager import (
    DECLARED,
    _until_parked,
    build,
    unwrap,
)


@pytest.mark.asyncio
async def test_enabling_commits_nonzero_weights(tmp_path: Path) -> None:
    harness = await build(tmp_path)
    unwrap(await harness.manager.enable(harness.digest))
    assert harness.state() is ResidencyState.READY
    assert int(harness.weights_held()) > 0
    assert harness.weights_held() == DECLARED


@pytest.mark.asyncio
async def test_expired_weight_lease_without_renewal_zeros_ledger_while_ready(
    tmp_path: Path,
) -> None:
    """The multidomain stress gap: sweeper reclaims WEIGHTS; residency stays READY."""
    ttl = Millis(5_000)
    harness = await build(tmp_path, policy=ManagerPolicy(weights_lease_ttl=ttl))
    unwrap(await harness.manager.enable(harness.digest))
    assert int(harness.weights_held()) > 0

    harness.clock.advance(ttl + Millis(1))
    reclaimed = await harness.memory.sweep_expired()
    assert reclaimed >= 1
    assert int(harness.weights_held()) == 0
    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_weight_lease_renewal_preserves_committed_bytes(tmp_path: Path) -> None:
    ttl = Millis(5_000)
    tick = Millis(1_000)
    harness = await build(
        tmp_path,
        policy=ManagerPolicy(
            weights_lease_ttl=ttl,
            weights_lease_renewal_enabled=True,
            eviction_tick_ms=tick,
        ),
    )
    unwrap(await harness.manager.enable(harness.digest))
    assert harness.weights_held() == DECLARED

    await _until_parked(harness.clock, 1)
    for _ in range(8):
        harness.clock.advance(tick)
        await asyncio.sleep(0)

    await harness.memory.sweep_expired()
    assert harness.weights_held() == DECLARED
    assert harness.state() is ResidencyState.READY


@pytest.mark.asyncio
async def test_weight_lease_rebind_restores_ledger_after_expiry(tmp_path: Path) -> None:
    ttl = Millis(5_000)
    harness = await build(tmp_path, policy=ManagerPolicy(weights_lease_ttl=ttl))
    unwrap(await harness.manager.enable(harness.digest))
    harness.clock.advance(ttl + Millis(1))
    await harness.memory.sweep_expired()
    assert int(harness.weights_held()) == 0

    await harness.manager._renew_weight_leases()
    assert harness.weights_held() == DECLARED
    assert harness.state() is ResidencyState.READY
    assert harness.residency.record(harness.digest).lease is not None


def test_status_report_surfaces_nvml_hbm_and_variance_within_5pct() -> None:
    weights = 10 * 1024**3
    kv = 20 * 1024**3
    used = weights + kv  # exact match → 0% variance
    total = 141 * 1024**3
    snap = MemorySnapshot(
        total=Bytes(total),
        reserve=Bytes(6 * 1024**3),
        allocatable=Bytes(total - 6 * 1024**3),
        outstanding=Bytes(weights + kv),
        pools={
            PoolId.KV: PoolUsage(
                pool=PoolId.KV, ceiling=Bytes(90 * 1024**3), outstanding=Bytes(kv), leases=2
            ),
            PoolId.WEIGHTS: PoolUsage(
                pool=PoolId.WEIGHTS,
                ceiling=Bytes(40 * 1024**3),
                outstanding=Bytes(weights),
                leases=3,
            ),
        },
        leases=5,
        tenants=1,
        oldest_lease_age=Millis(1),
        captured_at_ns=Nanos(1),
        device_hbm={
            "total_bytes": total,
            "used_bytes": used,
            "free_bytes": total - used,
            "provenance": "NVML",
        },
    )
    report = build_status_report(
        StatusSources(
            engine_state=lambda: EngineState.DEVICE_READY,
            memory_snapshot=lambda: snap,
            queue_depths=lambda: {},
            pending_completions=lambda: 0,
            list_aliases=lambda: (),
            alias_digest=lambda _a: None,
            residency_records=lambda: (),
            request_path_residency=True,
            resource_config=lambda: {"physical_hbm_bytes": None},
        )
    )
    assert report["resources"]["physical_hbm_bytes"]["provenance"] == "NVML"
    assert report["resources"]["used_hbm_bytes"]["value"] == used
    assert report["resources"]["weights_committed_bytes"]["value"] == weights
    assert report["resources"]["model_weight_bytes"]["value"] == weights
    assert report["resources"]["kv_cache_bytes"]["value"] == kv
    assert report["gpu"]["capability"] == "nvml"
    asserted = report["accounting"]
    assert asserted["accounted_bytes"] == used
    assert asserted["actual_nvml_used_bytes"] == used
    assert asserted["unaccounted_bytes"] == 0
    variance = abs(asserted["accounted_bytes"] - asserted["actual_nvml_used_bytes"]) / used
    assert variance <= 0.05


def test_status_report_flags_ready_without_weights() -> None:
    from dataclasses import dataclass

    @dataclass
    class _Rec:
        digest: str
        state: ResidencyState
        can_serve: bool
        holds_memory: bool
        generation: int = 1
        reason: str = "ready"
        since_ns: int = 0
        lease: str | None = None

    snap = MemorySnapshot(
        total=Bytes(1000),
        reserve=Bytes(100),
        allocatable=Bytes(900),
        outstanding=Bytes(0),
        pools={
            PoolId.KV: PoolUsage(
                pool=PoolId.KV, ceiling=Bytes(500), outstanding=Bytes(0), leases=0
            ),
            PoolId.WEIGHTS: PoolUsage(
                pool=PoolId.WEIGHTS, ceiling=Bytes(400), outstanding=Bytes(0), leases=0
            ),
        },
        leases=0,
        tenants=0,
        oldest_lease_age=Millis(0),
        captured_at_ns=Nanos(1),
    )
    report = build_status_report(
        StatusSources(
            engine_state=lambda: EngineState.DEVICE_READY,
            memory_snapshot=lambda: snap,
            queue_depths=lambda: {},
            pending_completions=lambda: 0,
            list_aliases=lambda: (),
            alias_digest=lambda _a: None,
            residency_records=lambda: (
                _Rec(
                    digest="abc",
                    state=ResidencyState.READY,
                    can_serve=True,
                    holds_memory=True,
                ),
            ),
            request_path_residency=True,
        )
    )
    assert report["accounting"]["divergence_warning"] is not None
    assert "weights_committed_bytes is 0" in report["accounting"]["divergence_warning"]


@pytest.mark.asyncio
async def test_snapshot_wire_carries_device_hbm_from_probe() -> None:
    from spark.common.clock import SystemClock
    from spark.common.context import Deadline
    from spark.interfaces.engine import DeviceReport, Frame, FrameKind
    from tests.fixtures.engine import start_fake_engine

    clock = SystemClock()
    device = DeviceReport(
        compute_capability="sm_90",
        architecture="amd64",
        driver_version="test",
        cuda_version="12.0",
        allocatable_bytes=Bytes(141 * 1024**3),
        bandwidth_bytes_per_second=Bytes(0),
        unified_memory_coherent=False,
        hbm_used_bytes=Bytes(30 * 1024**3),
        hbm_free_bytes=Bytes(111 * 1024**3),
    )
    engine = await start_fake_engine(clock=clock, device=device)
    try:
        # Inject a probe so SNAPSHOT refreshes used/free
        engine.handler._device_probe = lambda: device
        reply = await engine.channel.call(
            Frame(correlation="hbm-1", kind=FrameKind.SNAPSHOT, payload={}),
            Deadline.after(clock, Millis(5_000)),
        )
        assert reply.kind is FrameKind.RESULT
        assert reply.payload["device_hbm"]["provenance"] == "NVML"
        assert reply.payload["device_hbm"]["used_bytes"] == 30 * 1024**3
        from spark.memory.remote import RemoteBudgetClient

        client = RemoteBudgetClient(engine.channel, clock, call_timeout=Millis(5_000))
        snap = await client.refresh_snapshot()
        assert snap is not None
        assert snap.device_hbm is not None
        assert int(snap.device_hbm["used_bytes"]) == 30 * 1024**3
    finally:
        await engine.aclose()
