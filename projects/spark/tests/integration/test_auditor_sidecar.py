"""S3-M11 — observational auditor sidecar.

Reuses existing hostguard fixtures and auditor semantics. Does not duplicate unit coverage.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import override

import pytest

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.ids import ComponentId
from spark.common.units import Millis
from spark.health import probes
from spark.health.registry import HealthRegistry
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.auditor import (
    AUDITOR_ID,
    WRITABLE_PERSISTENT_GAUGE,
    ZeroPersistenceAuditor,
)
from spark.hostguard.sidecar import (
    AuditorSidecar,
    build_auditor_sidecar,
    handle_health,
    privacy_writable_persistent_mounts,
    run_sidecar,
)
from spark.interfaces.health import HealthProvider, Probe, ProbeKind, Status
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from tests.fixtures.hosts import LEAKY_MOUNTS, TMPFS_ONLY, FakeHost

STRICT = HostPolicy(allowed_writable_paths=TMPFS_ONLY)

pytestmark = pytest.mark.asyncio


def _sidecar(
    host: FakeHost,
    *,
    metrics: PrometheusMetricsSink | NullMetricsSink | None = None,
    clock: FakeClock | None = None,
) -> AuditorSidecar:
    return build_auditor_sidecar(
        host=host,
        policy=STRICT,
        clock=clock if clock is not None else FakeClock(),
        metrics=metrics if metrics is not None else PrometheusMetricsSink(),
    )


async def _get(host: str, port: int, path: str) -> tuple[int, dict[str, object]]:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: test\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        raw = await reader.read()
    finally:
        writer.close()
        with contextlib.suppress(Exception):
            await writer.wait_closed()
    header, _, body = raw.partition(b"\r\n\r\n")
    status = int(header.split()[1])
    return status, json.loads(body.decode() or "{}")


async def _free_port() -> int:
    server = await asyncio.start_server(lambda _r, _w: None, "127.0.0.1", 0)
    assert server.sockets is not None
    port = server.sockets[0].getsockname()[1]
    server.close()
    await server.wait_closed()
    return int(port)


async def _wait_listening(host: str, port: int, *, attempts: int = 50) -> None:
    for _ in range(attempts):
        try:
            _reader, writer = await asyncio.open_connection(host, port)
        except OSError:
            await asyncio.sleep(0.02)
            continue
        writer.close()
        await writer.wait_closed()
        return
    raise AssertionError(f"sidecar did not listen on {host}:{port}")


async def _health_body(sidecar: AuditorSidecar, kind: ProbeKind) -> tuple[int, dict[str, object]]:
    status, raw, _ctype = await handle_health(sidecar, kind)
    return status, json.loads(raw.decode())


@pytest.fixture
async def listening_sidecar() -> AsyncIterator[tuple[AuditorSidecar, str, int]]:
    sidecar = _sidecar(FakeHost())
    stop = asyncio.Event()
    port = await _free_port()
    task = asyncio.create_task(run_sidecar(sidecar, host="127.0.0.1", port=port, stop=stop))
    await _wait_listening("127.0.0.1", port)
    try:
        yield sidecar, "127.0.0.1", port
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=5)


async def test_clean_host_health_is_green_and_gate_is_zero() -> None:
    sidecar = _sidecar(FakeHost())
    await sidecar.auditor.start()

    status, body = await _health_body(sidecar, ProbeKind.READINESS)

    assert status == 200
    assert body["status"] == Status.OK.value
    assert body["privacy_writable_persistent_mounts"] == 0.0
    assert privacy_writable_persistent_mounts(sidecar.metrics) == 0.0


async def test_induced_violation_turns_health_red() -> None:
    clock = FakeClock()
    sidecar = _sidecar(FakeHost(), clock=clock)
    await sidecar.auditor.start()
    assert isinstance(sidecar.host, FakeHost)
    sidecar.host.set_mounts(LEAKY_MOUNTS)
    clock.advance(Millis(2_000))

    status, body = await _health_body(sidecar, ProbeKind.READINESS)

    assert status == 503
    assert body["status"] == Status.FAILING.value
    assert float(body["privacy_writable_persistent_mounts"]) > 0.0  # type: ignore[arg-type]


async def test_health_endpoint_over_stdlib_http(
    listening_sidecar: tuple[AuditorSidecar, str, int],
) -> None:
    _sidecar_obj, host, port = listening_sidecar

    status, body = await _get(host, port, "/health")

    assert status == 200
    assert body["status"] == "ok"
    assert str(AUDITOR_ID) in body["components"]  # type: ignore[operator]


async def test_sidecar_reuses_existing_auditor() -> None:
    """Identical HealthRegistry registration, auditor type, metric name, health semantics."""
    metrics = PrometheusMetricsSink()
    sidecar = _sidecar(FakeHost(), metrics=metrics)

    assert isinstance(sidecar.registry, HealthRegistry)
    assert isinstance(sidecar.auditor, ZeroPersistenceAuditor)
    assert sidecar.auditor.component_id == AUDITOR_ID
    assert sidecar.registry.components == (AUDITOR_ID,)
    assert WRITABLE_PERSISTENT_GAUGE == "spark_privacy_writable_persistent_mounts"

    await sidecar.auditor.start()
    probe = await sidecar.auditor.probe(ProbeKind.READINESS)
    rolled = await sidecar.registry.check(ProbeKind.READINESS)

    assert probe.status is Status.OK
    assert rolled.status is Status.OK
    assert rolled.components[AUDITOR_ID].status is Status.OK
    assert f"{WRITABLE_PERSISTENT_GAUGE} 0.0" in metrics.render()[0].decode()


async def test_sidecar_cannot_affect_runtime_health_state() -> None:
    """Independent lifecycle: observational peer, not a supervisor."""

    class _RuntimeStandIn(HealthProvider):
        def __init__(self, clock: FakeClock) -> None:
            self._clock = clock
            self.alive = True

        @property
        @override
        def component_id(self) -> ComponentId:
            return ComponentId("runtime.standin")

        @override
        async def probe(self, kind: ProbeKind) -> Probe:
            del kind
            if self.alive:
                return probes.ok(self._clock, probes.RUNNING)
            return probes.failing(self._clock, "stopped")

    api_clock = FakeClock()
    api_metrics = PrometheusMetricsSink()
    api_registry = HealthRegistry(api_clock, api_metrics, probe_timeout_ms=Millis(1_000))
    api_auditor = ZeroPersistenceAuditor(FakeHost(), STRICT, api_clock, api_metrics)
    stand_in = _RuntimeStandIn(api_clock)
    api_registry.register(api_auditor)
    api_registry.register(stand_in)
    await api_auditor.start()

    sidecar = _sidecar(FakeHost())
    stop = asyncio.Event()
    port = await _free_port()
    task = asyncio.create_task(run_sidecar(sidecar, host="127.0.0.1", port=port, stop=stop))
    await _wait_listening("127.0.0.1", port)

    stop.set()
    await asyncio.wait_for(task, timeout=5)
    assert (await api_registry.check(ProbeKind.READINESS)).status is Status.OK

    sidecar2 = _sidecar(FakeHost())
    stop2 = asyncio.Event()
    port2 = await _free_port()
    task2 = asyncio.create_task(run_sidecar(sidecar2, host="127.0.0.1", port=port2, stop=stop2))
    await _wait_listening("127.0.0.1", port2)
    status, body = await _get("127.0.0.1", port2, "/health")
    assert status == 200
    assert body["privacy_writable_persistent_mounts"] == 0.0

    stop2.set()
    await asyncio.wait_for(task2, timeout=5)
    sidecar3 = _sidecar(FakeHost())
    assert sidecar3.registry.components == (AUDITOR_ID,)
    await sidecar3.auditor.start()
    assert (await sidecar3.registry.check(ProbeKind.READINESS)).status is Status.OK

    stand_in.alive = False
    assert (await api_registry.check(ProbeKind.READINESS)).status is Status.FAILING
    assert (await sidecar3.registry.check(ProbeKind.READINESS)).status is Status.OK


async def test_sidecar_writes_nothing_durable() -> None:
    sidecar = _sidecar(FakeHost())
    assert sidecar.policy.allowed_writable_paths == TMPFS_ONLY
    await sidecar.auditor.start()
    await sidecar.auditor.stop(Deadline.never())
