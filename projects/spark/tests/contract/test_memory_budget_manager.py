"""The ``MemoryBudgetManager`` contract, run against **every** implementation.

Parametrised over the implementations rather than written once per class, and that is the
whole value of the file. ``InMemoryBudgetManager`` runs in the API process and
``RemoteBudgetClient`` runs across a socket to an authority in another one. If both satisfy
one suite, **the process boundary is a deployment detail rather than an architectural one** —
which is the claim Phase 2 makes and this is the test that backs it.

A bespoke suite per implementation would let the remote one drift: it would still have tests,
they would still pass, and nothing would notice that a denial reason had stopped surviving the
trip.

The remote case runs against ``tests/fixtures/engine.py``, which serves the **real** frame
handler over a **real** socket. Only the device is absent.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Final

import pytest

from spark.common.clock import SystemClock
from spark.common.context import WorkloadClass
from spark.common.ids import LeaseId, TenantId
from spark.common.result import Err, Ok
from spark.common.units import Bytes, Millis
from spark.interfaces.memory import (
    DenialReason,
    MemoryBudgetManager,
    PoolId,
    QuarantineReason,
    ReservationRequest,
)
from spark.memory.budget import BudgetPolicy
from spark.memory.remote import RemoteBudgetClient
from spark.observability.metrics import NullMetricsSink
from spark_engine.memory import CudaBudgetManager
from tests.fixtures.engine import default_budget, start_fake_engine

MIB: Final = Bytes(1024 * 1024)
TENANT: Final = TenantId("t1")


def _contract_policy() -> BudgetPolicy:
    """The same numbers ``default_budget`` uses, so the three subjects are comparable."""
    return BudgetPolicy(
        total_device_bytes=Bytes(16 * 1024**3),
        reserve_bytes=Bytes(2 * 1024**3),
        kv_pool_bytes=Bytes(10 * 1024**3),
        lease_ttl=Millis(60_000),
        max_leases=100,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=60.0,
    )


def _ask(amount: Bytes, *, pool: PoolId = PoolId.KV) -> ReservationRequest:
    return ReservationRequest(
        tenant=TENANT,
        pool=pool,
        requested=amount,
        workload=WorkloadClass.INTERACTIVE,
        ttl=Millis(60_000),
    )


@pytest.fixture(params=["in_process", "remote", "cuda"])
async def manager(request: pytest.FixtureRequest) -> AsyncIterator[MemoryBudgetManager]:
    """One suite, three implementations, one of them across a socket.

    ``cuda`` is the engine-side authority. It joined this fixture late, and the cost of its
    absence is the argument for the fixture existing: while it had bespoke tests it silently
    returned success for a commit against a released lease, for a double commit and for a 2x
    over-run, and reported ``no_capacity`` where every other implementation reports
    ``request_too_large``. Its own tests passed throughout.
    """
    clock = SystemClock()
    if request.param == "in_process":
        yield default_budget(clock)
        return
    if request.param == "cuda":
        yield CudaBudgetManager(_contract_policy(), clock, NullMetricsSink())
        return

    engine = await start_fake_engine(clock=clock)
    try:
        yield RemoteBudgetClient(engine.channel, clock, call_timeout=Millis(5_000))
    finally:
        await engine.aclose()


# -- the contract -----------------------------------------------------------------------


async def test_reserve_commit_release_lifecycle(manager: MemoryBudgetManager) -> None:
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)
    reservation = reserved.value
    assert reservation.lease
    assert reservation.bytes == MIB
    assert reservation.pool is PoolId.KV

    committed = await manager.commit(reservation.lease, MIB)
    assert isinstance(committed, Ok)

    await manager.release(reservation.lease, zeroize=True)


async def test_a_fence_is_monotonic_across_reservations(manager: MemoryBudgetManager) -> None:
    """The fence must survive the trip, or a stale holder becomes undetectable."""
    first = await manager.try_reserve(_ask(MIB))
    second = await manager.try_reserve(_ask(MIB))
    assert isinstance(first, Ok)
    assert isinstance(second, Ok)
    assert second.value.fence > first.value.fence


async def test_release_is_idempotent(manager: MemoryBudgetManager) -> None:
    """Cancellation and the sweeper race by design, so a double release must be safe."""
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)
    await manager.release(reserved.value.lease, zeroize=True)
    await manager.release(reserved.value.lease, zeroize=True)


async def test_releasing_an_unknown_lease_is_not_an_error(manager: MemoryBudgetManager) -> None:
    await manager.release(LeaseId("never-issued"), zeroize=True)


async def test_committing_a_released_lease_quarantines(manager: MemoryBudgetManager) -> None:
    """A commit against a lease the manager no longer knows is not a denial.

    Unlike a renewal, a commit *claims* something about how much memory is in use, so a
    holder making that claim about a lease that is gone is untrustworthy rather than mistaken.
    """
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)
    await manager.release(reserved.value.lease, zeroize=True)

    stale = await manager.commit(reserved.value.lease, MIB)
    assert isinstance(stale, Err)
    assert stale.error.reason is QuarantineReason.UNKNOWN_LEASE


async def test_double_commit_quarantines(manager: MemoryBudgetManager) -> None:
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)
    assert isinstance(await manager.commit(reserved.value.lease, MIB), Ok)

    again = await manager.commit(reserved.value.lease, MIB)
    assert isinstance(again, Err)
    assert again.error.reason is QuarantineReason.ALREADY_COMMITTED


async def test_an_overrun_beyond_tolerance_quarantines(manager: MemoryBudgetManager) -> None:
    """The asymmetric rule: using more than declared makes every later decision wrong."""
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)

    overrun = await manager.commit(reserved.value.lease, Bytes(int(MIB) * 2))
    assert isinstance(overrun, Err)
    assert overrun.error.reason is QuarantineReason.OVER_RUN
    assert overrun.error.declared == MIB


async def test_a_request_larger_than_the_pool_is_never_retryable(
    manager: MemoryBudgetManager,
) -> None:
    """``retry_after_ms is None`` is a claim, and it has to survive the trip.

    It means retrying identical work will fail identically, which is what lets the desktop
    show a real error instead of a spinner that never resolves.
    """
    denied = await manager.try_reserve(_ask(Bytes(1024**4)))
    assert isinstance(denied, Err)
    assert denied.error.reason is DenialReason.REQUEST_TOO_LARGE
    assert denied.error.retry_after_ms is None
    assert denied.error.would_need == Bytes(1024**4)


async def test_a_denial_carries_a_machine_readable_reason(manager: MemoryBudgetManager) -> None:
    """The desktop distinguishes 'try again shortly' from 'this will never fit'."""
    leases = []
    for _ in range(12):
        outcome = await manager.try_reserve(_ask(Bytes(1024**3)))
        if isinstance(outcome, Err):
            assert outcome.error.reason in {
                DenialReason.POOL_EXHAUSTED,
                DenialReason.OVER_TENANT_QUOTA,
                DenialReason.WOULD_BREACH_RESERVE,
            }
            assert outcome.error.retry_after_ms is not None
            break
        leases.append(outcome.value.lease)
    else:  # pragma: no cover — the pool is 10 GiB, so twelve 1 GiB asks must exhaust it
        pytest.fail("the pool never refused a reservation")

    for lease in leases:
        await manager.release(lease, zeroize=True)


async def test_renewing_an_unknown_lease_is_denied_not_quarantined(
    manager: MemoryBudgetManager,
) -> None:
    """A renewal claims nothing about usage, so a lost race is a mistake, not a lie."""
    denied = await manager.renew(LeaseId("never-issued"))
    assert isinstance(denied, Err)
    assert denied.error.reason is DenialReason.UNKNOWN_LEASE


async def test_renew_extends_a_live_lease(manager: MemoryBudgetManager) -> None:
    reserved = await manager.try_reserve(_ask(MIB))
    assert isinstance(reserved, Ok)
    renewed = await manager.renew(reserved.value.lease)
    assert isinstance(renewed, Ok)
    assert renewed.value.lease == reserved.value.lease


async def test_the_protocol_exposes_no_free_capacity_query(
    manager: MemoryBudgetManager,
) -> None:
    """The B1 defence, asserted on every implementation rather than on the Protocol.

    A remote client could re-introduce it as a convenience without touching
    ``interfaces/memory.py``, and the prohibition matters more here than anywhere: there is a
    real allocator behind it.
    """
    forbidden = {"free_bytes", "available", "capacity", "remaining", "free"}
    exposed = {name for name in dir(manager) if not name.startswith("_")}
    assert not (forbidden & exposed), f"a capacity query is exposed: {forbidden & exposed}"
