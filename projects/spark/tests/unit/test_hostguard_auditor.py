"""The auditor's job is the part a startup assertion cannot do: keep checking.

The load-bearing test is the one where a disk is mounted after start — that is a single
``docker exec`` away in production, leaves no trace in this process, and is exactly the
event that must take the instance out of rotation.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
import structlog

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.errors import HostInvariantError
from spark.common.units import Millis
from spark.health import probes
from spark.hostguard import assertions
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.auditor import (
    AUDITOR_ID,
    COMPLIANT,
    NOT_AUDITED,
    VIOLATIONS_GAUGE,
    VIOLATIONS_PRESENT,
    WRITABLE_PERSISTENT_GAUGE,
    ZeroPersistenceAuditor,
)
from spark.interfaces.health import ProbeKind, Status
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from tests.fixtures.hosts import LEAKY_MOUNTS, TMPFS_ONLY, FakeHost

STRICT = HostPolicy(allowed_writable_paths=TMPFS_ONLY)


@pytest.fixture(autouse=True)
def _quiet_logging() -> Iterator[None]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    root.handlers, root.level = [logging.NullHandler()], logging.CRITICAL
    try:
        yield
    finally:
        root.handlers, root.level = saved_handlers, saved_level
        structlog.reset_defaults()


def _auditor(
    host: FakeHost,
    *,
    clock: FakeClock | None = None,
    metrics: NullMetricsSink | PrometheusMetricsSink | None = None,
    min_interval_ms: int = 1_000,
) -> ZeroPersistenceAuditor:
    return ZeroPersistenceAuditor(
        host,
        STRICT,
        clock if clock is not None else FakeClock(),
        metrics if metrics is not None else NullMetricsSink(),
        min_interval_ms=Millis(min_interval_ms),
    )


async def test_a_compliant_host_starts() -> None:
    auditor = _auditor(FakeHost())

    await auditor.start()

    assert auditor.violations == ()
    assert auditor.component_id == AUDITOR_ID


async def test_a_non_compliant_host_refuses_to_start() -> None:
    auditor = _auditor(FakeHost(swap_bytes=4 * 1024**3))

    with pytest.raises(HostInvariantError, match=assertions.SWAP_ENABLED):
        await auditor.start()


async def test_readiness_is_failing_before_the_first_audit() -> None:
    auditor = _auditor(FakeHost())

    startup = await auditor.probe(ProbeKind.STARTUP)

    assert startup.status is Status.FAILING
    assert startup.detail.code == NOT_AUDITED


async def test_startup_reports_the_boot_audit_rather_than_re_running_it() -> None:
    host = FakeHost()
    auditor = _auditor(host)
    await auditor.start()
    reads_after_start = host.reads

    probe = await auditor.probe(ProbeKind.STARTUP)

    assert probe.status is Status.OK
    assert probe.detail.code == COMPLIANT
    assert host.reads == reads_after_start


async def test_liveness_stays_ok_because_a_mount_is_not_a_reason_to_kill_the_process() -> None:
    host = FakeHost()
    auditor = _auditor(host)
    await auditor.start()
    host.set_mounts(LEAKY_MOUNTS)

    probe = await auditor.probe(ProbeKind.LIVENESS)

    assert probe.status is Status.OK
    assert probe.detail.code == probes.RUNNING


async def test_readiness_catches_a_disk_mounted_after_start() -> None:
    # The whole reason the auditor exists rather than a one-shot boot assertion.
    clock = FakeClock()
    host = FakeHost()
    auditor = _auditor(host, clock=clock)
    await auditor.start()

    host.set_mounts(LEAKY_MOUNTS)
    clock.advance(Millis(2_000))
    probe = await auditor.probe(ProbeKind.READINESS)

    assert probe.status is Status.FAILING
    assert probe.detail.code == VIOLATIONS_PRESENT
    assert probe.detail.facts["writable_persistent"] == 2


async def test_readiness_recovers_when_the_host_is_fixed() -> None:
    clock = FakeClock()
    host = FakeHost(mounts=LEAKY_MOUNTS)
    auditor = _auditor(host, clock=clock)

    assert (await auditor.probe(ProbeKind.READINESS)).status is Status.FAILING

    host.set_mounts("overlay / overlay ro 0 0\ntmpfs /tmp tmpfs rw 0 0")
    clock.advance(Millis(2_000))

    assert (await auditor.probe(ProbeKind.READINESS)).status is Status.OK


async def test_the_re_audit_is_throttled_so_scraping_is_not_load() -> None:
    clock = FakeClock()
    host = FakeHost()
    auditor = _auditor(host, clock=clock, min_interval_ms=1_000)
    await auditor.probe(ProbeKind.READINESS)
    reads = host.reads

    clock.advance(Millis(500))
    await auditor.probe(ProbeKind.READINESS)

    assert host.reads == reads


async def test_the_throttle_expires_on_the_injected_clock() -> None:
    clock = FakeClock()
    host = FakeHost()
    auditor = _auditor(host, clock=clock, min_interval_ms=1_000)
    await auditor.probe(ProbeKind.READINESS)
    reads = host.reads

    clock.advance(Millis(1_001))
    await auditor.probe(ProbeKind.READINESS)

    assert host.reads == reads + 1


async def test_a_probe_is_stamped_from_the_clock() -> None:
    clock = FakeClock()
    auditor = _auditor(FakeHost(), clock=clock)
    clock.advance(Millis(7))

    probe = await auditor.probe(ProbeKind.READINESS)

    assert probe.checked_at_ns == clock.now_ns()


async def test_stop_releases_nothing_and_completes() -> None:
    auditor = _auditor(FakeHost())
    await auditor.start()

    await auditor.stop(Deadline.never())


async def test_a_zero_is_published_for_every_code() -> None:
    metrics = PrometheusMetricsSink()
    auditor = _auditor(FakeHost(), metrics=metrics)
    await auditor.start()

    text = metrics.render()[0].decode()

    assert VIOLATIONS_GAUGE == "spark_privacy_host_violations"
    for code in assertions.ALL_CODES:
        assert f'code="{code}"' in text
    assert f"{WRITABLE_PERSISTENT_GAUGE} 0.0" in text


async def test_a_violation_raises_its_gauge_and_the_writable_count() -> None:
    metrics = PrometheusMetricsSink()
    auditor = _auditor(FakeHost(mounts=LEAKY_MOUNTS), metrics=metrics)

    await auditor.probe(ProbeKind.READINESS)
    text = metrics.render()[0].decode()

    assert f'{VIOLATIONS_GAUGE}{{code="{assertions.ROOTFS_WRITABLE}"}} 1.0' in text
    assert f"{WRITABLE_PERSISTENT_GAUGE} 2.0" in text


async def test_audits_are_counted_by_outcome() -> None:
    metrics = PrometheusMetricsSink()
    clock = FakeClock()
    auditor = _auditor(FakeHost(mounts=LEAKY_MOUNTS), clock=clock, metrics=metrics)

    await auditor.probe(ProbeKind.READINESS)
    clock.advance(Millis(2_000))
    await auditor.probe(ProbeKind.READINESS)

    text = metrics.render()[0].decode()
    assert f'spark_privacy_audits_total{{outcome="{VIOLATIONS_PRESENT}"}} 2.0' in text
