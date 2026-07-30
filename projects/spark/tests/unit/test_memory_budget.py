"""The budget authority. Step 9's exit criteria are the first three sections.

The rules under test are the ones that decide whether a machine survives contention:
concurrent reservations never exceed the budget, a stale holder is refused, an abandoned
lease is reclaimed, and every denial says *why* in a form the desktop can act on.

Everything runs on a `FakeClock`. A test suite that sleeps to observe an expiry is either
slow or flaky, and usually both.
"""

from __future__ import annotations

import asyncio

import pytest

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.errors import ConfigurationError, ProtocolViolationError
from spark.common.ids import LeaseId
from spark.common.result import Err, Ok, is_err, is_ok, unwrap
from spark.common.units import Bytes, Millis, kib
from spark.interfaces.health import ProbeKind, Status
from spark.interfaces.memory import DenialReason, PoolId, QuarantineReason
from spark.memory import budget as budget_module
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink
from tests.fixtures.memory import (
    ALLOCATABLE,
    KV_POOL,
    TENANT_A,
    TENANT_B,
    ask,
    manager,
    policy,
)

NEVER_ISSUED = LeaseId("lease-that-never-existed")

# -- exit criterion 1: concurrent reservations never exceed the budget ------------------


async def test_concurrent_reservations_never_exceed_the_pool() -> None:
    # Twenty callers race for a pool that fits four. Exactly four may win — and the sum of
    # what was granted must not exceed the ceiling even by one byte, because on a device
    # the byte over the line is an out-of-memory kill that takes every tenant with it.
    clock = FakeClock()
    mgr = manager(clock=clock, budget=policy(max_leases=64))
    chunk = Bytes(int(KV_POOL) // 4)

    results = await asyncio.gather(*(mgr.try_reserve(ask(chunk)) for _ in range(20)))

    granted = [r for r in results if is_ok(r)]
    assert len(granted) == 4
    assert sum(int(unwrap(r).bytes) for r in granted) <= int(KV_POOL)
    assert mgr.snapshot().pools[PoolId.KV].outstanding == KV_POOL


async def test_released_bytes_become_available_again() -> None:
    mgr = manager()
    full = await mgr.try_reserve(ask(KV_POOL))
    assert is_ok(full)

    assert is_err(await mgr.try_reserve(ask(Bytes(1))))
    await mgr.release(unwrap(full).lease, zeroize=True)

    assert is_ok(await mgr.try_reserve(ask(Bytes(1))))


async def test_the_reserve_is_never_handed_out() -> None:
    # Weights and KV each fit their own ceiling, but together they would eat the reserve.
    # The reserve is what pays for failing gracefully, so it is refused rather than lent.
    mgr = manager()
    weights = Bytes(int(ALLOCATABLE) - int(KV_POOL) + kib(1))
    assert is_ok(await mgr.try_reserve(ask(weights, pool=PoolId.WEIGHTS)))

    outcome = await mgr.try_reserve(ask(KV_POOL))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.WOULD_BREACH_RESERVE


async def test_a_settled_under_run_returns_the_difference_to_the_pool() -> None:
    mgr = manager()
    lease = unwrap(await mgr.try_reserve(ask(KV_POOL)))

    assert isinstance(await mgr.commit(lease.lease, Bytes(int(KV_POOL) // 2)), Ok)

    assert is_ok(await mgr.try_reserve(ask(Bytes(int(KV_POOL) // 2))))


# -- exit criterion 2: a stale fence is rejected ----------------------------------------


async def test_the_current_holder_passes_the_fence_check() -> None:
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    assert isinstance(await mgr.check_fence(reservation.lease, reservation.fence), Ok)


async def test_a_stale_fence_is_rejected() -> None:
    # The scenario the fence exists for: a holder that cannot be asked to stop, still
    # believing it owns bytes that have been handed to somebody else. Two holders writing
    # to the same memory is the one failure with no recovery and no log entry — the symptom
    # is another tenant's tokens appearing in an answer.
    clock = FakeClock()
    mgr = manager(clock=clock)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    outcome = await mgr.check_fence(reservation.lease, reservation.fence - 1)

    assert isinstance(outcome, Err)
    assert outcome.error.reason is QuarantineReason.STALE_FENCE


async def test_a_renewal_keeps_the_fence_valid() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    clock.advance(Millis(500))
    renewed = unwrap(await mgr.renew(reservation.lease))

    assert renewed.fence == reservation.fence
    assert isinstance(await mgr.check_fence(reservation.lease, reservation.fence), Ok)


async def test_the_fence_of_a_reclaimed_lease_is_unknown_not_merely_stale() -> None:
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))
    await mgr.release(reservation.lease, zeroize=True)

    outcome = await mgr.check_fence(reservation.lease, reservation.fence)

    assert isinstance(outcome, Err)
    assert outcome.error.reason is QuarantineReason.UNKNOWN_LEASE


async def test_fences_advance_when_custody_changes_hands() -> None:
    mgr = manager()
    first = unwrap(await mgr.try_reserve(ask(kib(1))))
    await mgr.release(first.lease, zeroize=True)

    second = unwrap(await mgr.try_reserve(ask(kib(1))))

    assert second.fence > first.fence


# -- exit criterion 3: an expired lease is reclaimed ------------------------------------


async def test_an_expired_lease_is_reclaimed_by_the_sweep() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    unwrap(await mgr.try_reserve(ask(KV_POOL, ttl=Millis(500))))

    clock.advance(Millis(501))

    assert await mgr.sweep_expired() == 1
    assert is_ok(await mgr.try_reserve(ask(KV_POOL)))


async def test_a_live_lease_survives_the_sweep() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    unwrap(await mgr.try_reserve(ask(kib(1), ttl=Millis(5_000))))

    clock.advance(Millis(1_000))

    assert await mgr.sweep_expired() == 0
    assert mgr.snapshot().leases == 1


async def test_a_renewing_holder_keeps_its_bytes_indefinitely() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1), ttl=Millis(1_000))))

    for _ in range(5):
        clock.advance(Millis(900))
        assert is_ok(await mgr.renew(reservation.lease))
        assert await mgr.sweep_expired() == 0

    assert mgr.snapshot().leases == 1


async def test_renewing_too_late_fails_and_reclaims_the_bytes() -> None:
    # The holder is alive but late. Letting it renew would make the TTL unenforceable at
    # exactly the moment it matters.
    clock = FakeClock()
    mgr = manager(clock=clock)
    reservation = unwrap(await mgr.try_reserve(ask(KV_POOL, ttl=Millis(500))))

    clock.advance(Millis(501))
    outcome = await mgr.renew(reservation.lease)

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.LEASE_EXPIRED
    assert mgr.snapshot().leases == 0


async def test_the_background_sweeper_reclaims_without_being_asked() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock, sweep_interval=Millis(100))
    await mgr.start()
    unwrap(await mgr.try_reserve(ask(KV_POOL, ttl=Millis(50))))

    while clock.sleepers == 0:
        await asyncio.sleep(0)
    clock.advance(Millis(100))
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert mgr.snapshot().leases == 0
    await mgr.stop(Deadline.after(clock, Millis(100)))


# -- denial reasons: each one distinct, and each one actionable -------------------------


async def test_a_request_larger_than_the_pool_is_never_retried() -> None:
    # retry_after_ms=None is a claim, not a shrug: it lets the desktop show a real error
    # instead of a spinner that never resolves.
    mgr = manager()

    outcome = await mgr.try_reserve(ask(Bytes(int(KV_POOL) + 1)))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.REQUEST_TOO_LARGE
    assert outcome.error.retry_after_ms is None


async def test_pool_exhaustion_says_when_to_come_back() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    unwrap(await mgr.try_reserve(ask(KV_POOL, ttl=Millis(800))))
    clock.advance(Millis(300))

    outcome = await mgr.try_reserve(ask(kib(1)))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.POOL_EXHAUSTED
    assert outcome.error.retry_after_ms == 500


async def test_one_tenant_cannot_take_the_whole_kv_pool() -> None:
    # A tenant is a desktop. One desktop opening long sessions until the pool is full does
    # not fail — it succeeds, and every other desktop is refused from then on.
    mgr = manager(budget=policy(tenant_share_pct=50.0, max_leases=64))
    half = Bytes(int(KV_POOL) // 2)
    assert is_ok(await mgr.try_reserve(ask(half, tenant=TENANT_A)))

    outcome = await mgr.try_reserve(ask(Bytes(1), tenant=TENANT_A))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.OVER_TENANT_QUOTA
    assert is_ok(await mgr.try_reserve(ask(half, tenant=TENANT_B)))


async def test_the_tenant_quota_does_not_apply_to_weights() -> None:
    # Weights are shared infrastructure. Charging them to whichever tenant triggered the
    # load would deny the second tenant the very model they both intend to use.
    mgr = manager(budget=policy(tenant_share_pct=10.0))

    outcome = await mgr.try_reserve(ask(kib(30), tenant=TENANT_A, pool=PoolId.WEIGHTS))

    assert is_ok(outcome)


async def test_the_lease_ceiling_is_enforced() -> None:
    # A cap on lease *count*, independent of bytes: the table is walked on every sweep, and
    # unbounded growth turns a cheap backstop into a latency problem.
    mgr = manager(budget=policy(max_leases=2))
    for _ in range(2):
        assert is_ok(await mgr.try_reserve(ask(Bytes(1))))

    outcome = await mgr.try_reserve(ask(Bytes(1)))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.LEASE_LIMIT


async def test_a_draining_manager_refuses_everything() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    await mgr.start()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))
    await mgr.stop(Deadline.after(clock, Millis(100)))

    reserve = await mgr.try_reserve(ask(kib(1)))
    renew = await mgr.renew(reservation.lease)

    assert isinstance(reserve, Err)
    assert reserve.error.reason is DenialReason.SHUTTING_DOWN
    assert isinstance(renew, Err)
    assert renew.error.reason is DenialReason.SHUTTING_DOWN


async def test_the_phase_1_ledger_never_claims_fragmentation() -> None:
    # NO_CAPACITY means "free in total but not in a usable shape", which only an allocator
    # can know. A byte-counting ledger claiming it would be a lie that a Phase 2 swap then
    # has to preserve.
    mgr = manager()
    reasons = set()
    for amount in (Bytes(1), KV_POOL, Bytes(int(KV_POOL) + 1)):
        for _ in range(3):
            outcome = await mgr.try_reserve(ask(amount))
            if isinstance(outcome, Err):
                reasons.add(outcome.error.reason)

    assert DenialReason.NO_CAPACITY not in reasons


async def test_a_denial_reports_what_was_needed() -> None:
    mgr = manager()

    outcome = await mgr.try_reserve(ask(Bytes(int(KV_POOL) + 99)))

    assert isinstance(outcome, Err)
    assert outcome.error.would_need == int(KV_POOL) + 99


async def test_a_zero_byte_reservation_is_a_caller_bug_not_a_denial() -> None:
    mgr = manager()

    with pytest.raises(ProtocolViolationError, match="positive number of bytes"):
        await mgr.try_reserve(ask(Bytes(0)))


# -- commit: the over-run rule ---------------------------------------------------------


async def test_a_faithful_commit_is_accepted() -> None:
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(4))))

    assert isinstance(await mgr.commit(reservation.lease, kib(4)), Ok)


async def test_an_over_run_within_tolerance_is_accepted() -> None:
    # Zero tolerance would quarantine on allocator rounding.
    mgr = manager(budget=policy(overrun_pct=5.0))
    reservation = unwrap(await mgr.try_reserve(ask(Bytes(1_000))))

    assert isinstance(await mgr.commit(reservation.lease, Bytes(1_040)), Ok)


async def test_an_over_run_beyond_tolerance_is_quarantined() -> None:
    # A runner that used materially more than it declared invalidates every admission
    # decision that was computed from that declaration.
    mgr = manager(budget=policy(overrun_pct=5.0))
    reservation = unwrap(await mgr.try_reserve(ask(Bytes(1_000))))

    outcome = await mgr.commit(reservation.lease, Bytes(1_060))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is QuarantineReason.OVER_RUN
    assert outcome.error.declared == 1_000
    assert outcome.error.actual == 1_060


async def test_a_quarantined_over_run_is_still_charged() -> None:
    # The ledger tracks reality, not permission. Not recording it would leave every later
    # decision wrong in the same direction — the direction that kills the process.
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(Bytes(1_000))))

    await mgr.commit(reservation.lease, Bytes(2_000))

    assert mgr.snapshot().pools[PoolId.KV].outstanding == 2_000


async def test_committing_an_unknown_lease_is_a_quarantine() -> None:
    mgr = manager()

    outcome = await mgr.commit(unwrap(await mgr.try_reserve(ask(kib(1)))).lease, kib(1))
    assert isinstance(outcome, Ok)

    second = await mgr.commit(NEVER_ISSUED, kib(1))
    assert isinstance(second, Err)
    assert second.error.reason is QuarantineReason.UNKNOWN_LEASE


async def test_committing_twice_is_a_quarantine() -> None:
    # A second commit means the runner's accounting of its own memory is not single-valued,
    # which makes every figure it reports untrustworthy.
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))
    await mgr.commit(reservation.lease, kib(1))

    outcome = await mgr.commit(reservation.lease, kib(1))

    assert isinstance(outcome, Err)
    assert outcome.error.reason is QuarantineReason.ALREADY_COMMITTED


async def test_a_negative_actual_is_a_caller_bug() -> None:
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    with pytest.raises(ProtocolViolationError, match="must not be negative"):
        await mgr.commit(reservation.lease, Bytes(-1))


# -- release: idempotent by contract ---------------------------------------------------


async def test_releasing_twice_is_not_an_error() -> None:
    # Cancellation and the sweeper race by design. Making the double release an error would
    # turn a normal race into an alarm.
    mgr = manager()
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    await mgr.release(reservation.lease, zeroize=True)
    await mgr.release(reservation.lease, zeroize=True)

    assert mgr.snapshot().leases == 0


async def test_releasing_an_unknown_lease_is_not_an_error() -> None:
    mgr = manager()

    await mgr.release(NEVER_ISSUED, zeroize=True)


async def test_declining_to_zeroize_kv_is_recorded() -> None:
    # Phase 1 has no device memory to wipe, so the only honest thing to do with the flag is
    # to record when a caller declines it on a pool that holds decoded user content.
    clock = FakeClock()
    log = _RecordingLog()
    mgr = InMemoryBudgetManager(policy(), clock, NullMetricsSink(), logger=log)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1))))

    await mgr.release(reservation.lease, zeroize=False)

    assert "kv_released_without_zeroize" in log.warnings


async def test_declining_to_zeroize_scratch_is_unremarkable() -> None:
    clock = FakeClock()
    log = _RecordingLog()
    mgr = InMemoryBudgetManager(policy(), clock, NullMetricsSink(), logger=log)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1), pool=PoolId.SCRATCH)))

    await mgr.release(reservation.lease, zeroize=False)

    assert log.warnings == []


# -- renew ------------------------------------------------------------------------------


async def test_renewing_an_unknown_lease_is_a_denial_not_a_quarantine() -> None:
    # Unlike commit, a renewal claims nothing about how much memory is in use, so a holder
    # that lost a race with the sweeper is mistaken rather than untrustworthy.
    mgr = manager()

    outcome = await mgr.renew(NEVER_ISSUED)

    assert isinstance(outcome, Err)
    assert outcome.error.reason is DenialReason.UNKNOWN_LEASE
    assert outcome.error.retry_after_ms is None


# -- health -----------------------------------------------------------------------------


async def test_startup_fails_until_started() -> None:
    mgr = manager()

    assert (await mgr.probe(ProbeKind.STARTUP)).status is Status.FAILING
    await mgr.start()
    assert (await mgr.probe(ProbeKind.STARTUP)).status is Status.OK
    await mgr.stop(Deadline.never())


async def test_readiness_fails_while_draining() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)
    await mgr.start()
    await mgr.stop(Deadline.after(clock, Millis(100)))

    probe = await mgr.probe(ProbeKind.READINESS)

    assert probe.status is Status.FAILING
    assert probe.detail.code == budget_module.DRAINING


async def test_readiness_fails_if_the_sweeper_is_not_running() -> None:
    # Bounded lease lifetime is a correctness control. Without a sweeper it becomes a slow
    # leak that nothing else in the system reports.
    mgr = manager()

    probe = await mgr.probe(ProbeKind.READINESS)

    assert probe.status is Status.FAILING
    assert probe.detail.code == budget_module.SWEEPER_STOPPED


async def test_readiness_degrades_under_pressure_rather_than_failing() -> None:
    # Degraded, not failing: the runtime can still serve, and removing it from rotation
    # would move the load to a node that is probably just as busy.
    clock = FakeClock()
    mgr = manager(clock=clock, budget=policy(max_leases=64))
    await mgr.start()
    unwrap(await mgr.try_reserve(ask(KV_POOL)))
    unwrap(await mgr.try_reserve(ask(Bytes(int(ALLOCATABLE) - int(KV_POOL)), pool=PoolId.WEIGHTS)))

    probe = await mgr.probe(ProbeKind.READINESS)

    assert probe.status is Status.DEGRADED
    assert probe.detail.code == budget_module.PRESSURE
    await mgr.stop(Deadline.after(clock, Millis(100)))


async def test_liveness_ignores_capacity_entirely() -> None:
    # A full machine is alive. Conflating the two turns a busy node into a restart loop.
    clock = FakeClock()
    mgr = manager(clock=clock)
    unwrap(await mgr.try_reserve(ask(KV_POOL)))

    assert (await mgr.probe(ProbeKind.LIVENESS)).status is Status.OK


async def test_start_is_idempotent() -> None:
    clock = FakeClock()
    mgr = manager(clock=clock)

    await mgr.start()
    await mgr.start()

    assert (await mgr.probe(ProbeKind.READINESS)).status is Status.OK
    await mgr.stop(Deadline.after(clock, Millis(100)))


# -- policy validation ------------------------------------------------------------------


def test_a_policy_that_over_commits_the_device_is_refused_at_construction() -> None:
    with pytest.raises(ConfigurationError, match="exceeds total"):
        BudgetPolicy(
            total_device_bytes=kib(10),
            reserve_bytes=kib(5),
            kv_pool_bytes=kib(6),
            lease_ttl=Millis(1_000),
            max_leases=8,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=60.0,
        )


def test_a_policy_with_no_reserve_is_refused() -> None:
    # A device with no reserve fails by out-of-memory kill instead of by denial, which is
    # the difference between a bad minute and a bad hour.
    with pytest.raises(ConfigurationError, match="reserve_bytes"):
        policy(reserve=Bytes(0))


def test_a_policy_with_immortal_leases_is_refused() -> None:
    with pytest.raises(ConfigurationError, match="leases must expire"):
        policy(ttl=Millis(0))


@pytest.mark.parametrize("share", [0.0, 100.1])
def test_an_impossible_tenant_share_is_refused(share: float) -> None:
    with pytest.raises(ConfigurationError, match="max_tenant_share_pct"):
        policy(tenant_share_pct=share)


def test_an_undeclared_pool_is_bounded_only_by_the_device() -> None:
    # The Phase 1 behaviour, kept as the default: a deployment that has said nothing
    # about weights gets the old semantics rather than a ceiling somebody guessed.
    subject = policy()

    assert subject.ceiling(PoolId.KV) == KV_POOL
    assert subject.ceiling(PoolId.WEIGHTS) == ALLOCATABLE
    assert subject.ceiling(PoolId.ACTIVATION) == ALLOCATABLE
    assert subject.tenant_ceiling(PoolId.WEIGHTS) is None


def test_declared_weight_and_activation_ceilings_bind() -> None:
    subject = policy(weights_pool=kib(20), activation_pool=kib(5))

    assert subject.ceiling(PoolId.WEIGHTS) == kib(20)
    assert subject.ceiling(PoolId.ACTIVATION) == kib(5)
    # Scratch stays uncapped: it is genuinely transient and bounded by the inflight
    # window, so a ceiling here would be a number with no way to choose it.
    assert subject.ceiling(PoolId.SCRATCH) == ALLOCATABLE


async def test_a_model_larger_than_the_weights_ceiling_is_denied_not_admitted() -> None:
    """The rule that makes a residency plan enforceable.

    Without a weights ceiling this reservation succeeds, because weights were bounded
    only by what was allocatable — and the bytes it took were bytes the KV pool had
    already been sized to use. The engine pre-allocates that pool at startup and never
    gives it back (B8), so the over-commit surfaces later, as a kill, somewhere else.
    """
    subject = manager(budget=policy(weights_pool=kib(20)))

    first = await subject.try_reserve(ask(kib(18), pool=PoolId.WEIGHTS))
    second = await subject.try_reserve(ask(kib(18), pool=PoolId.WEIGHTS))

    assert is_ok(first)
    assert is_err(second)
    # `pool_exhausted`, naming the limit that was actually met, rather than a generic
    # capacity failure that sends an operator looking at the wrong number.
    assert second.error.reason is DenialReason.POOL_EXHAUSTED


def test_every_declared_ceiling_counts_against_the_device() -> None:
    # reserve + kv + weights + activation = 11 KiB against a 10 KiB device. Each pool on
    # its own fits, which is exactly why summing only two of them was not enough.
    with pytest.raises(ConfigurationError, match="exceeds total"):
        BudgetPolicy(
            total_device_bytes=kib(10),
            reserve_bytes=kib(1),
            kv_pool_bytes=kib(4),
            weights_pool_bytes=kib(4),
            activation_pool_bytes=kib(2),
            lease_ttl=Millis(1_000),
            max_leases=8,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=60.0,
        )


@pytest.mark.parametrize("pool", ["weights_pool", "activation_pool"])
def test_a_declared_ceiling_of_zero_is_refused(pool: str) -> None:
    # Zero is not "no ceiling" — it is a pool that can never be used. Omitting the field
    # is how a deployment says it has no opinion.
    with pytest.raises(ConfigurationError, match="must be positive when declared"):
        # The kwarg NAME is the parameter under test, so mypy resolves `**dict` against
        # the first field rather than the one being set. Unavoidable with dynamic keys.
        policy(**{pool: Bytes(0)})  # type: ignore[arg-type]


def test_the_overrun_limit_is_the_declared_amount_plus_tolerance() -> None:
    assert policy(overrun_pct=5.0).overrun_limit(Bytes(1_000)) == 1_050


# -- shared fixtures --------------------------------------------------------------------


class _RecordingLog:
    """Captures the event names so a test can assert that a warning was raised at all."""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def info(self, event: str, **fields: object) -> None:
        del event, fields

    def debug(self, event: str, **fields: object) -> None:
        del event, fields

    def warning(self, event: str, **fields: object) -> None:
        del fields
        self.warnings.append(event)

    def error(self, event: str, **fields: object) -> None:
        del event, fields

    def exception(self, event: str, **fields: object) -> None:
        del event, fields
