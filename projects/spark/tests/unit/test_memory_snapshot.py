"""The observability view: correct arithmetic, and no identities in it."""

from __future__ import annotations

from spark.common.clock import FakeClock
from spark.common.result import unwrap
from spark.common.units import Bytes, Millis, kib
from spark.interfaces.memory import PoolId
from spark.memory import snapshot as snapshot_module
from spark.memory.snapshot import MemorySnapshot, PoolUsage
from spark.observability.metrics import PrometheusMetricsSink
from tests.fixtures.memory import ALLOCATABLE, KV_POOL, RESERVE, TENANT_A, TENANT_B, ask, manager


async def test_a_fresh_manager_reports_an_empty_device() -> None:
    view = manager().snapshot()

    assert view.outstanding == 0
    assert view.utilisation == 0.0
    assert view.headroom == ALLOCATABLE
    assert view.leases == 0
    assert view.tenants == 0


async def test_utilisation_is_measured_against_allocatable_not_total() -> None:
    # Against total, a device at 100 % of what it may hand out would read as comfortable,
    # because the remaining slice is the reserve that is never lent.
    mgr = manager()
    unwrap(await mgr.try_reserve(ask(ALLOCATABLE, pool=PoolId.WEIGHTS)))

    view = mgr.snapshot()

    assert view.utilisation == 1.0
    assert view.headroom == 0
    assert int(view.total) - int(view.allocatable) == int(RESERVE)


async def test_pool_usage_is_reported_per_pool() -> None:
    mgr = manager()
    unwrap(await mgr.try_reserve(ask(kib(10), pool=PoolId.KV)))
    unwrap(await mgr.try_reserve(ask(kib(20), pool=PoolId.WEIGHTS)))

    view = mgr.snapshot()

    assert view.pools[PoolId.KV].outstanding == kib(10)
    assert view.pools[PoolId.KV].ceiling == KV_POOL
    assert view.pools[PoolId.WEIGHTS].outstanding == kib(20)
    assert view.pools[PoolId.SCRATCH].outstanding == 0
    assert view.outstanding == kib(30)


async def test_every_pool_appears_even_when_unused() -> None:
    # A missing series and a zero series look identical on a dashboard until the alert on
    # "no data" fires for the wrong reason.
    view = manager().snapshot()

    assert set(view.pools) == set(PoolId)


async def test_tenants_are_counted_never_named() -> None:
    # The count is capacity information. The list would be a record of who used the
    # machine, on a server whose premise is that it keeps none.
    mgr = manager()
    unwrap(await mgr.try_reserve(ask(kib(1), tenant=TENANT_A)))
    unwrap(await mgr.try_reserve(ask(kib(1), tenant=TENANT_B)))

    view = mgr.snapshot()

    assert view.tenants == 2
    assert TENANT_A not in repr(view)


async def test_the_oldest_lease_age_is_the_leak_detector() -> None:
    # A lease renewed forever and never released looks like healthy load in every other
    # metric; here it is a floor that rises and never comes back down.
    clock = FakeClock()
    mgr = manager(clock=clock)
    reservation = unwrap(await mgr.try_reserve(ask(kib(1), ttl=Millis(1_000))))

    for _ in range(4):
        clock.advance(Millis(900))
        unwrap(await mgr.renew(reservation.lease))

    assert mgr.snapshot().oldest_lease_age == 3_600


def test_headroom_never_goes_negative() -> None:
    # An over-run is recorded honestly, which can put a pool above its ceiling. Clamping
    # keeps the metric readable while the quarantine is dealt with.
    usage = PoolUsage(pool=PoolId.KV, ceiling=kib(1), outstanding=kib(2), leases=1)

    assert usage.headroom == 0
    assert usage.utilisation == 2.0


def test_an_empty_pool_reports_zero_rather_than_dividing_by_zero() -> None:
    usage = PoolUsage(pool=PoolId.KV, ceiling=Bytes(0), outstanding=Bytes(0), leases=0)

    assert usage.utilisation == 0.0


async def test_publishing_emits_the_device_shape() -> None:
    metrics = PrometheusMetricsSink()
    mgr = manager()
    unwrap(await mgr.try_reserve(ask(kib(1))))

    snapshot_module.publish(mgr.snapshot(), metrics)

    body = metrics.render()[0].decode()
    assert f"{snapshot_module.TOTAL_GAUGE} {float(mgr.snapshot().total)}" in body
    assert f'{snapshot_module.CEILING_GAUGE}{{pool="kv"}} {float(KV_POOL)}' in body
    assert f"{snapshot_module.TENANTS_GAUGE} 1.0" in body


def test_the_snapshot_is_immutable() -> None:
    view = manager().snapshot()

    assert isinstance(view, MemorySnapshot)
    assert not hasattr(view, "__dict__")
