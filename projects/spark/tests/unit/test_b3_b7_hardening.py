"""B3–B7 hardening: inflight wiring, disconnect cancel, recover residents."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import FakeClock
from spark.common.ids import LeaseId, ModelDigest
from spark.common.result import Err, Ok
from spark.common.units import Millis
from spark.gateway.cancel_watch import aiter_with_disconnect_watch, watch_disconnect
from spark.interfaces.model_manager import EnableError, EnableFailure, ResidencyState
from spark.models.manager import ManagerPolicy, ModelManager
from spark.models.residency import InflightTracker, ResidencyMachine
from spark.models.manifest import ResidencyTier
from spark.models.residency_policy import ResidencyPolicy
from spark.observability.metrics import NullMetricsSink

DIGEST = ModelDigest("sha256:" + "b" * 64)
LEASE = LeaseId("lease-engine-lost-1")

HOLDS_MEMORY = frozenset(
    {
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
        ResidencyState.DRAINING,
    }
)


def _to_ready(residency: ResidencyMachine, digest: ModelDigest = DIGEST) -> None:
    for state in (
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
    ):
        lease = LEASE if state in HOLDS_MEMORY else None
        outcome = residency.transition(digest, state, reason="setup", lease=lease)
        assert isinstance(outcome, Ok), outcome


@pytest.mark.asyncio
async def test_inflight_enter_leave_updates_count() -> None:
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)
    assert tracker.count(DIGEST) == 0
    tracker.enter(DIGEST)
    tracker.enter(DIGEST)
    assert tracker.count(DIGEST) == 2
    tracker.leave(DIGEST)
    assert tracker.count(DIGEST) == 1
    assert tracker.last_idle_ns(DIGEST) is None
    tracker.leave(DIGEST)
    assert tracker.count(DIGEST) == 0
    assert tracker.last_idle_ns(DIGEST) is not None


def test_warm_cold_eviction_refuses_while_inflight() -> None:
    """B3: eviction must not select a resident with inflight_count > 0."""
    clock = FakeClock()
    now = clock.now_ns()
    assert (
        ResidencyPolicy.should_evict(
            tier=ResidencyTier.WARM,
            idle_timeout_s=1,
            inflight_count=2,
            last_idle_ns=None,
            since_ns=now,
            now_ns=now,
        )
        is False
    )
    assert (
        ResidencyPolicy.should_evict(
            tier=ResidencyTier.COLD,
            idle_timeout_s=1,
            inflight_count=1,
            last_idle_ns=now,
            since_ns=now,
            now_ns=now,
        )
        is False
    )
    assert (
        ResidencyPolicy.should_evict(
            tier=ResidencyTier.COLD,
            idle_timeout_s=1,
            inflight_count=0,
            last_idle_ns=now,
            since_ns=now,
            now_ns=now,
        )
        is True
    )


@pytest.mark.asyncio
async def test_watch_disconnect_cancels_token() -> None:
    cancel = CancelToken()
    request = MagicMock(spec=Request)
    request.is_disconnected = AsyncMock(side_effect=[False, True])

    await watch_disconnect(request, cancel)
    assert cancel.cancelled
    assert cancel.reason is CancelReason.CLIENT_GONE


@pytest.mark.asyncio
async def test_aiter_disconnect_stops_stream() -> None:
    cancel = CancelToken()
    request = MagicMock(spec=Request)
    request.is_disconnected = AsyncMock(return_value=False)

    async def source():
        yield 1
        yield 2
        yield 3

    out: list[int] = []

    async def consume() -> None:
        async for item in aiter_with_disconnect_watch(request, cancel, source()):
            out.append(item)
            if item == 1:
                cancel.cancel(CancelReason.CLIENT_GONE)

    await consume()
    assert out == [1]
    assert cancel.reason is CancelReason.CLIENT_GONE


@pytest.mark.asyncio
async def test_recover_residents_flag_off() -> None:
    clock = FakeClock()
    metrics = NullMetricsSink()
    residency = ResidencyMachine(clock, metrics)
    manager = ModelManager(
        registry=MagicMock(),
        aliases=MagicMock(),
        residency=residency,
        memory=MagicMock(),
        runners=MagicMock(),
        clock=clock,
        metrics=metrics,
        policy=ManagerPolicy(
            eviction_enabled=False,
            reload_on_engine_recover=False,
            weights_lease_ttl=Millis(60_000),
            load_deadline=Millis(30_000),
        ),
    )
    manager._started = True
    manager._pending_recover = {DIGEST}
    result = await manager.recover_residents()
    assert result["skipped"] == 1
    assert result["ready"] == 0


@pytest.mark.asyncio
async def test_note_engine_lost_records_pending() -> None:
    clock = FakeClock()
    metrics = NullMetricsSink()
    residency = ResidencyMachine(clock, metrics)
    _to_ready(residency)

    memory = MagicMock()
    memory.release = AsyncMock()

    manager = ModelManager(
        registry=MagicMock(),
        aliases=MagicMock(),
        residency=residency,
        memory=memory,
        runners=MagicMock(),
        clock=clock,
        metrics=metrics,
        policy=ManagerPolicy(eviction_enabled=False),
    )
    manager._started = True
    manager._handles[DIGEST] = MagicMock()
    manager._recoverable.add(DIGEST)

    pending = await manager.note_engine_lost()
    assert DIGEST in pending
    assert residency.record(DIGEST).state is ResidencyState.ABSENT
    assert DIGEST not in manager._handles
    memory.release.assert_awaited()


@pytest.mark.asyncio
async def test_recover_residents_reenables() -> None:
    clock = FakeClock()
    metrics = NullMetricsSink()
    residency = ResidencyMachine(clock, metrics)
    registry = MagicMock()
    registry.scan = AsyncMock()

    manager = ModelManager(
        registry=registry,
        aliases=MagicMock(),
        residency=residency,
        memory=MagicMock(),
        runners=MagicMock(),
        clock=clock,
        metrics=metrics,
        policy=ManagerPolicy(
            eviction_enabled=False,
            reload_on_engine_recover=True,
            weights_lease_ttl=Millis(60_000),
            load_deadline=Millis(30_000),
        ),
    )
    manager._started = True
    manager._pending_recover = {DIGEST}

    handle = MagicMock()
    with patch.object(manager, "_enable_locked", new=AsyncMock(return_value=Ok(handle))):
        result = await manager.recover_residents()

    assert result == {"skipped": 0, "ready": 1, "failed": 0}
    assert DIGEST in manager._recoverable
    assert not manager._pending_recover


@pytest.mark.asyncio
async def test_recover_residents_counts_enable_failure() -> None:
    clock = FakeClock()
    metrics = NullMetricsSink()
    manager = ModelManager(
        registry=MagicMock(scan=AsyncMock()),
        aliases=MagicMock(),
        residency=ResidencyMachine(clock, metrics),
        memory=MagicMock(),
        runners=MagicMock(),
        clock=clock,
        metrics=metrics,
        policy=ManagerPolicy(
            eviction_enabled=False,
            reload_on_engine_recover=True,
            weights_lease_ttl=Millis(60_000),
            load_deadline=Millis(30_000),
        ),
    )
    manager._started = True
    manager._pending_recover = {DIGEST}
    err = EnableError(failure=EnableFailure.UNKNOWN_DIGEST, code="unknown_digest")
    with patch.object(manager, "_enable_locked", new=AsyncMock(return_value=Err(err))):
        result = await manager.recover_residents()
    assert result["failed"] == 1
    assert result["ready"] == 0
