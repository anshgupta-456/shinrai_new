"""The registry's contract is about misbehaviour: hangs, exceptions, and nothing wired.

Those are the cases that decide whether an orchestrator can trust this process, and
they are the cases a happy-path test never reaches.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import pytest
import structlog

from spark.common.clock import FakeClock, SystemClock
from spark.common.errors import WiringError
from spark.common.ids import ComponentId
from spark.common.units import Millis
from spark.health import probes
from spark.health.registry import (
    PROBE_FAILURES,
    PROBE_SECONDS,
    REGISTRY_ID,
    STATUS_GAUGE,
    HealthRegistry,
)
from spark.interfaces.health import ProbeKind, Status
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from tests.fixtures.health import FakeProvider


@pytest.fixture(autouse=True)
def _quiet_logging() -> Iterator[None]:
    """The registry logs a warning per timeout; keep it out of the test report."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    root.handlers, root.level = [logging.NullHandler()], logging.CRITICAL
    try:
        yield
    finally:
        root.handlers, root.level = saved_handlers, saved_level
        structlog.reset_defaults()


def _registry(
    *providers: FakeProvider,
    timeout_ms: int = 50,
    metrics: NullMetricsSink | PrometheusMetricsSink | None = None,
) -> HealthRegistry:
    registry = HealthRegistry(
        SystemClock(),
        metrics if metrics is not None else NullMetricsSink(),
        probe_timeout_ms=Millis(timeout_ms),
    )
    for provider in providers:
        registry.register(provider)
    return registry


async def test_all_healthy_components_roll_up_to_ok() -> None:
    registry = _registry(FakeProvider("memory"), FakeProvider("scheduler"))

    health = await registry.check(ProbeKind.READINESS)

    assert health.status is Status.OK
    assert health.kind is ProbeKind.READINESS
    assert set(health.components) == {ComponentId("memory"), ComponentId("scheduler")}


async def test_one_failing_component_fails_the_system() -> None:
    registry = _registry(FakeProvider("memory"), FakeProvider("models", status=Status.FAILING))

    health = await registry.check(ProbeKind.READINESS)

    assert health.status is Status.FAILING
    assert health.components[ComponentId("memory")].status is Status.OK
    assert health.components[ComponentId("models")].status is Status.FAILING


async def test_a_degraded_component_still_serves() -> None:
    registry = _registry(FakeProvider("models", status=Status.DEGRADED), FakeProvider("memory"))

    health = await registry.check(ProbeKind.READINESS)

    assert health.status is Status.DEGRADED


async def test_the_probe_kind_reaches_every_provider() -> None:
    provider = FakeProvider("memory")
    registry = _registry(provider)

    await registry.check(ProbeKind.STARTUP)
    await registry.check(ProbeKind.LIVENESS)

    assert provider.calls == [ProbeKind.STARTUP, ProbeKind.LIVENESS]


async def test_a_component_may_answer_differently_per_kind() -> None:
    # The whole reason the three kinds exist: a runner with no free KV is alive and
    # not ready, and collapsing that distinction either kills it or keeps feeding it.
    registry = _registry(
        FakeProvider(
            "runner",
            per_kind={ProbeKind.LIVENESS: Status.OK, ProbeKind.READINESS: Status.FAILING},
        )
    )

    assert (await registry.check(ProbeKind.LIVENESS)).status is Status.OK
    assert (await registry.check(ProbeKind.READINESS)).status is Status.FAILING


async def test_a_hanging_probe_is_bounded_and_reported_as_failing() -> None:
    registry = _registry(FakeProvider("wedged", delay_s=30.0), timeout_ms=20)

    health = await asyncio.wait_for(registry.check(ProbeKind.LIVENESS), timeout=5)

    probe = health.components[ComponentId("wedged")]
    assert health.status is Status.FAILING
    assert probe.detail.code == probes.PROBE_TIMEOUT
    assert probe.detail.facts["timeout_ms"] == 20


async def test_a_hanging_probe_does_not_delay_a_healthy_one() -> None:
    # Sequential probing would make the endpoint's latency the sum of every component's
    # worst case, which is how a health check becomes the reason a process looks sick.
    registry = _registry(FakeProvider("wedged", delay_s=30.0), FakeProvider("fine"), timeout_ms=20)

    health = await registry.check(ProbeKind.READINESS)

    assert health.components[ComponentId("fine")].status is Status.OK
    assert health.components[ComponentId("wedged")].status is Status.FAILING


async def test_a_raising_probe_becomes_a_failing_component_not_an_exception() -> None:
    registry = _registry(FakeProvider("broken", raises=RuntimeError("kv table corrupt")))

    health = await registry.check(ProbeKind.READINESS)

    probe = health.components[ComponentId("broken")]
    assert probe.status is Status.FAILING
    assert probe.detail.code == probes.PROBE_RAISED
    # The exception's message never becomes a fact: it is unbounded, untrusted text.
    assert "corrupt" not in str(probe.detail.facts)


async def test_cancellation_propagates_because_it_means_shutdown() -> None:
    registry = _registry(FakeProvider("slow", delay_s=30.0), timeout_ms=10_000)
    task = asyncio.create_task(registry.check(ProbeKind.LIVENESS))
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task


async def test_an_empty_registry_is_failing_rather_than_vacuously_healthy() -> None:
    # Otherwise a runtime that wired up nothing passes readiness and takes traffic.
    registry = _registry()

    health = await registry.check(ProbeKind.READINESS)

    assert health.status is Status.FAILING
    assert health.components[REGISTRY_ID].detail.code == probes.NO_PROVIDERS


def test_registering_one_component_twice_is_a_wiring_error() -> None:
    registry = _registry(FakeProvider("memory"))

    with pytest.raises(WiringError, match="already registered"):
        registry.register(FakeProvider("memory"))


def test_a_non_positive_timeout_is_refused_at_construction() -> None:
    with pytest.raises(WiringError, match="must be positive"):
        HealthRegistry(FakeClock(), NullMetricsSink(), probe_timeout_ms=Millis(0))


async def test_the_rollup_is_stamped_from_the_clock() -> None:
    clock = FakeClock()
    registry = HealthRegistry(clock, NullMetricsSink(), probe_timeout_ms=Millis(50))
    registry.register(FakeProvider("memory"))
    clock.advance(Millis(5))

    health = await registry.check(ProbeKind.READINESS)

    assert health.checked_at_ns == clock.now_ns()


async def test_components_are_exposed_in_registration_order() -> None:
    registry = _registry(FakeProvider("a"), FakeProvider("b"), FakeProvider("c"))

    assert registry.components == (ComponentId("a"), ComponentId("b"), ComponentId("c"))


async def test_status_is_published_as_a_gauge_per_component() -> None:
    metrics = PrometheusMetricsSink()
    registry = _registry(
        FakeProvider("memory"), FakeProvider("models", status=Status.FAILING), metrics=metrics
    )

    await registry.check(ProbeKind.READINESS)
    text = metrics.render()[0].decode()

    assert STATUS_GAUGE == "spark_health_status"
    assert 'component="memory",kind="readiness"} 0.0' in text
    assert 'component="models",kind="readiness"} 2.0' in text


async def test_failures_are_counted_and_durations_observed() -> None:
    metrics = PrometheusMetricsSink()
    registry = _registry(FakeProvider("models", status=Status.FAILING), metrics=metrics)

    await registry.check(ProbeKind.READINESS)
    text = metrics.render()[0].decode()

    assert f"{PROBE_FAILURES}" in text
    assert 'component="models"' in text
    assert f"{PROBE_SECONDS}_bucket" in text


async def test_a_healthy_check_records_no_failures() -> None:
    metrics = PrometheusMetricsSink()
    registry = _registry(FakeProvider("memory"), metrics=metrics)

    await registry.check(ProbeKind.READINESS)

    assert PROBE_FAILURES not in metrics.render()[0].decode()
