"""The lease table's bookkeeping, and the sweeper loop.

The incremental totals are the part worth testing hard. They are maintained by hand on
four separate paths — issue, settle, drop, and the tenant-key eviction — and a ledger that
drifts by one lease's worth of bytes is invisible until the machine refuses work it could
have done.
"""

from __future__ import annotations

import asyncio

import pytest

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.ids import TenantId
from spark.common.units import Bytes, Millis, Nanos
from spark.interfaces.memory import PoolId
from spark.memory.leases import LeaseTable, TTLSweeper

TENANT_A = TenantId("tenant-a")
TENANT_B = TenantId("tenant-b")
TTL = Millis(1_000)


def _table(clock: FakeClock | None = None) -> tuple[LeaseTable, FakeClock]:
    the_clock = clock if clock is not None else FakeClock()
    return LeaseTable(the_clock), the_clock


def test_issuing_charges_the_pool_and_the_tenant() -> None:
    table, _ = _table()

    table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)

    assert table.pool_bytes(PoolId.KV) == 100
    assert table.tenant_pool_bytes(TENANT_A, PoolId.KV) == 100
    assert table.total_bytes() == 100
    assert len(table) == 1


def test_charges_are_scoped_to_the_pool_they_were_made_in() -> None:
    table, _ = _table()

    table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)
    table.issue(TENANT_A, PoolId.WEIGHTS, Bytes(700), TTL)

    assert table.tenant_pool_bytes(TENANT_A, PoolId.KV) == 100
    assert table.tenant_bytes(TENANT_A) == 800
    assert table.pool_bytes(PoolId.SCRATCH) == 0


def test_dropping_returns_the_bytes() -> None:
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)

    assert table.drop(lease.id) is not None

    assert table.total_bytes() == 0
    assert table.tenants() == 0


def test_dropping_twice_is_not_an_error_and_does_not_double_credit() -> None:
    # Cancellation and the sweeper race by design; both call drop.
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)
    table.issue(TENANT_B, PoolId.KV, Bytes(50), TTL)

    table.drop(lease.id)

    assert table.drop(lease.id) is None
    assert table.total_bytes() == 50


def test_settling_adjusts_the_ledger_by_the_difference() -> None:
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)

    settled = table.settle(lease, Bytes(60))

    assert settled.charged == 60
    assert table.pool_bytes(PoolId.KV) == 60


def test_settling_above_the_reservation_charges_reality() -> None:
    # The ledger tracks what is in use, not what was permitted. Under-charging an over-run
    # would leave every later admission decision wrong in the same direction.
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)

    table.settle(lease, Bytes(150))

    assert table.pool_bytes(PoolId.KV) == 150


def test_dropping_a_settled_lease_returns_the_settled_amount() -> None:
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)
    settled = table.settle(lease, Bytes(150))

    table.drop(settled.id)

    assert table.pool_bytes(PoolId.KV) == 0


def test_a_tenant_with_no_bytes_leaves_no_trace() -> None:
    # The tenant count is capacity information; a dict that only grows would make it a
    # record of who used the machine.
    table, _ = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(100), TTL)

    table.drop(lease.id)

    assert table.tenants() == 0
    assert table.tenant_bytes(TENANT_A) == 0


def test_fences_are_monotonic_across_issues() -> None:
    table, _ = _table()

    first = table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)
    second = table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)

    assert second.fence > first.fence
    assert table.fence == second.fence


def test_a_fence_survives_a_renewal() -> None:
    # Renewal is the same custody continuing. Bumping the fence would invalidate the
    # holder's own writes.
    table, clock = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)

    clock.advance(Millis(500))
    renewed = table.renew(lease)

    assert renewed.fence == lease.fence
    assert renewed.renewals == 1
    assert not renewed.expired(clock)


def test_a_renewal_extends_the_expiry_from_now() -> None:
    table, clock = _table()
    lease = table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)

    clock.advance(Millis(900))
    renewed = table.renew(lease)
    clock.advance(Millis(900))

    assert not renewed.expired(clock)
    assert lease.expired(clock)


def test_expiry_finds_only_the_lapsed() -> None:
    table, clock = _table()
    short = table.issue(TENANT_A, PoolId.KV, Bytes(10), Millis(100))
    table.issue(TENANT_A, PoolId.KV, Bytes(10), Millis(10_000))

    clock.advance(Millis(200))

    assert [lease.id for lease in table.expired()] == [short.id]


def test_soonest_expiry_is_the_retry_hint() -> None:
    table, clock = _table()
    table.issue(TENANT_A, PoolId.KV, Bytes(10), Millis(5_000))
    table.issue(TENANT_A, PoolId.KV, Bytes(10), Millis(800))

    clock.advance(Millis(300))

    assert table.soonest_expiry_ms() == 500


def test_an_empty_table_has_no_retry_hint() -> None:
    # None means "not a timing problem" — there is nothing whose expiry would help.
    table, _ = _table()

    assert table.soonest_expiry_ms() is None


def test_oldest_age_tracks_the_longest_lived_lease() -> None:
    table, clock = _table()
    table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)
    clock.advance(Millis(400))
    table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)

    assert table.oldest_age() == 400


def test_oldest_age_is_zero_when_nothing_is_held() -> None:
    table, _ = _table()

    assert table.oldest_age() == 0


def test_iterating_is_safe_while_dropping() -> None:
    # The sweeper iterates and drops in the same pass.
    table, _ = _table()
    for _ in range(3):
        table.issue(TENANT_A, PoolId.KV, Bytes(10), TTL)

    for lease in table:
        table.drop(lease.id)

    assert len(table) == 0


# -- sweeper ---------------------------------------------------------------------------


class _Counter:
    def __init__(self, *, raises: bool = False) -> None:
        self.calls = 0
        self._raises = raises

    async def __call__(self) -> int:
        self.calls += 1
        if self._raises:
            raise RuntimeError("reclaim failed")
        return 1


async def test_the_sweeper_calls_reclaim_on_every_interval() -> None:
    clock = FakeClock()
    reclaim = _Counter()
    sweeper = TTLSweeper(reclaim, clock, interval=Millis(100))

    await sweeper.start()
    for _ in range(3):
        await _tick(clock, Millis(100))

    assert reclaim.calls == 3
    await sweeper.stop(Deadline.after(clock, Millis(100)))


async def test_the_sweeper_reports_whether_it_is_running() -> None:
    # Read by the budget manager's readiness probe: a dead sweeper turns a bounded lease
    # lifetime into an unreported leak.
    clock = FakeClock()
    sweeper = TTLSweeper(_Counter(), clock, interval=Millis(100))

    # Read into locals: mypy narrows a property access and does not un-narrow it across an
    # `await`, so asserting on `sweeper.running` three times in one function would make the
    # third assertion unreachable in its view — and a test the type checker skips is a test.
    before = sweeper.running
    await sweeper.start()
    during = sweeper.running
    await sweeper.stop(Deadline.after(clock, Millis(100)))
    after = sweeper.running

    assert (before, during, after) == (False, True, False)


async def test_starting_twice_does_not_create_a_second_loop() -> None:
    clock = FakeClock()
    reclaim = _Counter()
    sweeper = TTLSweeper(reclaim, clock, interval=Millis(100))

    await sweeper.start()
    await sweeper.start()
    await _tick(clock, Millis(100))

    assert reclaim.calls == 1
    await sweeper.stop(Deadline.after(clock, Millis(100)))


async def test_a_failing_reclaim_does_not_stop_the_loop() -> None:
    # The failure mode of a stopped sweeper is unbounded growth, so one bad sweep must
    # never be terminal.
    clock = FakeClock()
    reclaim = _Counter(raises=True)
    sweeper = TTLSweeper(reclaim, clock, interval=Millis(100), logger=_SilentLog())

    await sweeper.start()
    await _tick(clock, Millis(100))
    await _tick(clock, Millis(100))

    assert reclaim.calls == 2
    assert sweeper.running
    await sweeper.stop(Deadline.after(clock, Millis(100)))


async def test_stopping_an_unstarted_sweeper_is_harmless() -> None:
    clock = FakeClock()
    sweeper = TTLSweeper(_Counter(), clock, interval=Millis(100))

    await sweeper.stop(Deadline.after(clock, Millis(100)))


async def test_stop_returns_even_when_the_deadline_has_already_passed() -> None:
    # Component.stop must return by its deadline. Unbounded teardown is how a container
    # becomes un-restartable.
    clock = FakeClock()
    sweeper = TTLSweeper(_Counter(), clock, interval=Millis(100))
    await sweeper.start()

    await sweeper.stop(Deadline(at_ns=Nanos(0)))

    assert not sweeper.running


def test_a_non_positive_interval_is_refused() -> None:
    with pytest.raises(ValueError, match="interval must be positive"):
        TTLSweeper(_Counter(), FakeClock(), interval=Millis(0))


class _SilentLog:
    """Swallows the expected exception report so the suite's output stays readable."""

    def exception(self, event: str, **fields: object) -> None:
        del event, fields

    def warning(self, event: str, **fields: object) -> None:
        del event, fields


async def _tick(clock: FakeClock, interval: Millis) -> None:
    """Advance past one sweep and let the loop run.

    Two yields, not one: the first releases the sleeper, the second lets the body run to
    the next `sleep` and re-park. Without the second, a test asserting on the call count
    races the loop it is driving.
    """
    while clock.sleepers == 0:
        await asyncio.sleep(0)
    clock.advance(interval)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
