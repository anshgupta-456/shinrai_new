"""Observational Zero-Persistence Auditor sidecar (S3-M11).

A second *deployment surface* for the existing auditor — not a second auditor, not a
deployment manager, and not a proxy for Spark.

Composition (identical to the API's hostguard wiring):

    HealthRegistry
          │
          ▼
    ZeroPersistenceAuditor
          │
          ▼
       /health

HTTP is stdlib-only so this module stays inside ``hostguard`` without violating the
gateway HTTP confinement contract. The sidecar never imports FastAPI, never loads models,
and never touches Spark's lifecycle.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Final
from urllib.parse import urlparse

from spark.common.clock import Clock, SystemClock
from spark.common.context import Deadline
from spark.common.errors import HostInvariantError, StartupError
from spark.common.units import Millis
from spark.health.registry import HealthRegistry
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.auditor import (
    AUDITOR_ID,
    WRITABLE_PERSISTENT_GAUGE,
    ZeroPersistenceAuditor,
)
from spark.hostguard.host import HostInspector, LinuxHost
from spark.interfaces.health import ProbeKind, Status
from spark.interfaces.metrics import MetricsSink
from spark.observability.logging import configure_logging, get_logger
from spark.observability.metrics import PrometheusMetricsSink

COMPONENT: Final = "hostguard.sidecar"
DEFAULT_HOST: Final = "0.0.0.0"  # noqa: S104 — bind inside the container; compose publishes loopback
DEFAULT_PORT: Final = 8903
"""Control-plane range 8900-8999 (Stateless 6.6). Loopback-published in compose."""

_log = get_logger(COMPONENT)


@dataclass(frozen=True, slots=True)
class AuditorSidecar:
    """The composed observational surface. Holds no Spark runtime graph."""

    registry: HealthRegistry
    auditor: ZeroPersistenceAuditor
    metrics: MetricsSink
    clock: Clock
    host: HostInspector
    policy: HostPolicy


def build_auditor_sidecar(
    *,
    host: HostInspector | None = None,
    policy: HostPolicy | None = None,
    clock: Clock | None = None,
    metrics: MetricsSink | None = None,
    probe_timeout_ms: Millis = Millis(1_000),
) -> AuditorSidecar:
    """Compose the existing HealthRegistry + ZeroPersistenceAuditor.

    Callers inject fakes in tests. Production uses :class:`LinuxHost` and a strict
    :class:`HostPolicy`. No second policy type is introduced.
    """
    resolved_clock = clock if clock is not None else SystemClock()
    resolved_metrics = metrics if metrics is not None else PrometheusMetricsSink()
    resolved_host = host if host is not None else linux_host_from_environ()
    resolved_policy = policy if policy is not None else policy_from_environ()

    registry = HealthRegistry(resolved_clock, resolved_metrics, probe_timeout_ms=probe_timeout_ms)
    auditor = ZeroPersistenceAuditor(
        resolved_host, resolved_policy, resolved_clock, resolved_metrics
    )
    registry.register(auditor)
    return AuditorSidecar(
        registry=registry,
        auditor=auditor,
        metrics=resolved_metrics,
        clock=resolved_clock,
        host=resolved_host,
        policy=resolved_policy,
    )


def linux_host_from_environ() -> LinuxHost:
    """Construct :class:`LinuxHost` against optional host-visibility bind paths.

    Compose mounts host pseudo-files at ``/host/proc/...`` and ``/host/sys/...``.
    Unset env → default in-container paths (``/proc/meminfo``, …).
    """
    return LinuxHost(
        meminfo=Path(os.environ.get("SPARK_AUDITOR_MEMINFO", "/proc/meminfo")),
        mounts=Path(os.environ.get("SPARK_AUDITOR_MOUNTS", "/proc/mounts")),
        power_state=Path(os.environ.get("SPARK_AUDITOR_POWER_STATE", "/sys/power/state")),
    )


def policy_from_environ() -> HostPolicy:
    """Privacy policy without importing ``spark.config`` (import-linter boundary).

    Mirrors ``config/production.toml`` ``[privacy]`` when unset. Operators override via
    ``SPARK_AUDITOR_*`` for the observational process only — never a second policy engine.
    """
    default_tmp = Path("/tmp")  # noqa: S108 — tmpfs scratch, asserted by hostguard
    allowed = tuple(
        Path(part.strip())
        for part in os.environ.get("SPARK_AUDITOR_ALLOWED_WRITABLE", str(default_tmp)).split(",")
        if part.strip()
    ) or (default_tmp,)
    return HostPolicy(
        require_readonly_rootfs=_env_bool("SPARK_AUDITOR_REQUIRE_READONLY_ROOTFS", default=True),
        require_swap_disabled=_env_bool("SPARK_AUDITOR_REQUIRE_SWAP_DISABLED", default=True),
        require_hibernation_masked=_env_bool(
            "SPARK_AUDITOR_REQUIRE_HIBERNATION_MASKED", default=True
        ),
        require_coredumps_disabled=_env_bool(
            "SPARK_AUDITOR_REQUIRE_COREDUMPS_DISABLED", default=True
        ),
        allowed_writable_paths=allowed,
    )


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def privacy_writable_persistent_mounts(metrics: MetricsSink) -> float:
    """Completion-gate value from the shipped gauge name."""
    if not isinstance(metrics, PrometheusMetricsSink):
        return 0.0
    prefix = f"{WRITABLE_PERSISTENT_GAUGE} "
    for line in metrics.render()[0].decode().splitlines():
        if line.startswith(prefix) and not line.startswith(f"{WRITABLE_PERSISTENT_GAUGE}{{"):
            return float(line.split()[-1])
    return 0.0


async def handle_health(sidecar: AuditorSidecar, kind: ProbeKind) -> tuple[int, bytes, str]:
    """Return status code, body, content-type for a health probe."""
    system = await sidecar.registry.check(kind)
    code = (
        HTTPStatus.OK
        if system.status in (Status.OK, Status.DEGRADED)
        else HTTPStatus.SERVICE_UNAVAILABLE
    )
    components = {str(comp_id): probe.status.value for comp_id, probe in system.components.items()}
    body = {
        "status": system.status.value,
        "components": components,
        "privacy_writable_persistent_mounts": privacy_writable_persistent_mounts(sidecar.metrics),
    }
    return int(code), json.dumps(body, separators=(",", ":")).encode("utf-8"), "application/json"


async def handle_metrics(sidecar: AuditorSidecar) -> tuple[int, bytes, str]:
    if isinstance(sidecar.metrics, PrometheusMetricsSink):
        payload, content_type = sidecar.metrics.render()
        return int(HTTPStatus.OK), payload, content_type
    return int(HTTPStatus.OK), b"# no metrics\n", "text/plain; version=0.0.4"


def _route(path: str) -> tuple[str, ProbeKind | None]:
    route = (urlparse(path).path or "/").rstrip("/") or "/"
    if route in {"/health", "/health/ready"}:
        return "health", ProbeKind.READINESS
    if route == "/health/live":
        return "health", ProbeKind.LIVENESS
    if route == "/metrics":
        return "metrics", None
    return "missing", None


async def _serve_connection(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    sidecar: AuditorSidecar,
) -> None:
    try:
        request_line = await reader.readline()
        if not request_line:
            return
        while True:
            line = await reader.readline()
            if line in {b"\r\n", b"\n", b""}:
                break

        parts = request_line.decode("latin-1", errors="replace").split()
        method = parts[0] if parts else ""
        target = parts[1] if len(parts) > 1 else "/"

        if method != "GET":
            status, body, content_type = (
                int(HTTPStatus.METHOD_NOT_ALLOWED),
                b'{"error":"method_not_allowed"}',
                "application/json",
            )
        else:
            kind_name, probe_kind = _route(target)
            if kind_name == "health" and probe_kind is not None:
                status, body, content_type = await handle_health(sidecar, probe_kind)
            elif kind_name == "metrics":
                status, body, content_type = await handle_metrics(sidecar)
            else:
                status, body, content_type = (
                    int(HTTPStatus.NOT_FOUND),
                    b'{"error":"not_found"}',
                    "application/json",
                )

        reason = HTTPStatus(status).phrase
        header = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Connection: close\r\n"
            f"Cache-Control: no-store\r\n"
            f"\r\n"
        ).encode("latin-1")
        writer.write(header + body)
        await writer.drain()
    finally:
        writer.close()
        with contextlib.suppress(Exception):
            await writer.wait_closed()


async def run_sidecar(
    sidecar: AuditorSidecar,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    stop: asyncio.Event | None = None,
) -> None:
    """Start the observational HTTP surface. Does not supervise or contact Spark."""
    await sidecar.auditor.start()
    stop_event = stop if stop is not None else asyncio.Event()

    server = await asyncio.start_server(
        lambda r, w: _serve_connection(r, w, sidecar),
        host=host,
        port=port,
    )
    sockets = server.sockets or ()
    bound = ", ".join(str(sock.getsockname()) for sock in sockets)
    _log.info(
        "auditor_sidecar_listening",
        component=COMPONENT,
        bind=bound,
        auditor=str(AUDITOR_ID),
    )

    async with server:
        serve_task = asyncio.create_task(server.serve_forever())
        stop_task = asyncio.create_task(stop_event.wait())
        _done, pending = await asyncio.wait(
            {serve_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
        )
        server.close()
        await server.wait_closed()
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if serve_task.done() and not serve_task.cancelled():
            exc = serve_task.exception()
            if exc is not None:
                raise exc

    await sidecar.auditor.stop(Deadline.never())
    _log.info("auditor_sidecar_stopped", component=COMPONENT)


def main(argv: list[str] | None = None) -> None:
    """``python -m spark.hostguard.sidecar`` — observational process entry."""
    del argv
    configure_logging(level="INFO", json_output=True)
    bind_host = os.environ.get("SPARK_AUDITOR_HOST", DEFAULT_HOST)
    port = int(os.environ.get("SPARK_AUDITOR_PORT", str(DEFAULT_PORT)))

    async def _run() -> None:
        sidecar = build_auditor_sidecar()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _on_signal() -> None:
            stop.set()

        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, _on_signal)

        try:
            await run_sidecar(sidecar, host=bind_host, port=port, stop=stop)
        except HostInvariantError as err:
            _log.error("host_invariant_violation", error=str(err))
            raise SystemExit(1) from err
        except StartupError as err:
            _log.error("sidecar_startup_failed", error=str(err))
            raise SystemExit(78) from err

    asyncio.run(_run())


if __name__ == "__main__":
    main()
