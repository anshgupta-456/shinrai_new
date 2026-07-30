"""``EngineSupervisor``: spawn the engine, handshake, watch it, restart it.

The one component that knows the engine is a *process* rather than an object. Everything
above it sees an ``EngineState`` and an ``EngineChannel``.

Three decisions carry the weight, and each is a place where the obvious behaviour is wrong.

**The handshake reconciliation is a boot gate, not a log line.** If the engine measures less
allocatable memory than ``total_device_bytes`` claims, the runtime refuses to start. Starting
anyway and warning means every admission decision for the life of the process is computed
against memory that does not exist, and the first symptom is an out-of-memory kill under
load.

**``LOST`` fails closed and never falls back to a local ledger.** Keeping the service "up" by
admitting against the last known budget is an advisory ledger describing memory nobody owns,
at the moment it is least likely to be right.

**Restart is bounded.** A crash loop that restarts forever is an outage that hides itself;
``FAILED`` is terminal and requires an operator, which is the honest end state.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from spark.bootstrap.channel import UnixChannel, is_unix_socket_supported
from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.errors import ConfigurationError
from spark.common.ids import ComponentId
from spark.common.units import Millis
from spark.health import probes
from spark.interfaces.engine import (
    DeviceReport,
    EngineChannel,
    EngineFailure,
    EngineFailureKind,
    EngineStartupError,
    EngineState,
    Frame,
    FrameKind,
)
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.metrics import MetricsSink
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "bootstrap.supervisor"
SUPERVISOR_ID: Final = ComponentId(COMPONENT)

STATE_GAUGE: Final = metric_name("engine", "state")
RESTARTS: Final = metric_name("engine", "restarts_total")
HANDSHAKE_SECONDS: Final = metric_name("engine", "handshake_seconds")

_HANDSHAKE_BUCKETS: Final = (0.1, 0.5, 1.0, 5.0, 15.0, 30.0, 60.0)

_SOCKET_MODE: Final = 0o600
"""Owner only. The socket is the authority's front door; anything wider makes it a shared one."""

_PERCENT: Final = 100.0


@dataclass(frozen=True, slots=True)
class SupervisorPolicy:
    """The knobs, translated from settings by ``bootstrap``."""

    spawn_timeout: Millis = Millis(120_000)
    handshake_timeout: Millis = Millis(30_000)
    restart_max_attempts: int = 3
    restart_backoff: Millis = Millis(1_000)

    allocatable_tolerance_pct: float = 5.0
    """How far the measured probe may fall below the configured total before boot refuses."""

    def __post_init__(self) -> None:
        if self.spawn_timeout <= 0 or self.handshake_timeout <= 0:
            raise ConfigurationError("engine timeouts must be positive")
        if self.restart_max_attempts < 0:
            raise ConfigurationError("restart_max_attempts must not be negative")
        if not 0.0 <= self.allocatable_tolerance_pct < _PERCENT:
            raise ConfigurationError("allocatable_tolerance_pct must be in [0, 100)")


def default_engine_address() -> str | tuple[str, int]:
    """A socket path where the platform supports one, a concrete loopback port otherwise.

    Windows has no asyncio AF_UNIX, so the development machine cannot exercise the production
    transport. Returning a loopback address there is what lets every test above the socket run
    on the dev machine — the alternative is a whole tier of untestable code, which is the
    failure mode the two-distribution split exists to avoid.

    **The port is resolved here, before the spawn, and that is not incidental.** Passing port 0
    would have the *child* bind an arbitrary port that the parent has no way to learn, so the
    parent would retry against port 0 until its deadline — a hang, not an error. The address the
    supervisor hands the child has to be one the supervisor can also connect to.
    """
    if is_unix_socket_supported():
        return str(Path(tempfile.gettempdir()) / f"spark-engine-{uuid.uuid4().hex[:8]}.sock")
    return ("127.0.0.1", _free_loopback_port())


def _free_loopback_port() -> int:
    """Ask the OS for a port, then release it so the child can claim it.

    A small race — something else could take the port in between — accepted because the
    alternative is worse: an address the parent cannot predict. A lost race presents as a spawn
    failure, which is diagnosable, rather than as a connect timeout, which is not.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


class EngineSupervisor:
    """A ``HealthProvider`` and the ``EngineControl`` implementation."""

    def __init__(
        self,
        address: str | tuple[str, int],
        clock: Clock,
        metrics: MetricsSink,
        *,
        argv: tuple[str, ...] | None = None,
        policy: SupervisorPolicy | None = None,
        logger: Any | None = None,
        spawns: bool = True,
    ) -> None:
        self._address = address
        self._clock = clock
        self._metrics = metrics
        self._argv = argv if argv is not None else (sys.executable, "-m", "spark_engine")
        self._spawns = spawns
        """Whether this supervisor starts the engine or attaches to a running one.

        ``True`` is the original behaviour and stays the default. ``False`` is the
        two-container topology: the engine is a peer the orchestrator started and restarts, so
        there is no child to spawn, watch or terminate. See ``EngineLaunch`` in
        ``config.settings`` for why the distinction has to be explicit.

        A boolean rather than importing the enum: ``bootstrap`` may read settings, but this
        module sits below ``config`` in the layer contract and cannot."""
        self._policy = policy if policy is not None else SupervisorPolicy()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._state = EngineState.ABSENT
        self._process: asyncio.subprocess.Process | None = None
        self._channel: UnixChannel | None = None
        self._device: DeviceReport | None = None
        self._restarts = 0
        self._watch: asyncio.Task[None] | None = None

    @property
    def component_id(self) -> ComponentId:
        return SUPERVISOR_ID

    @property
    def state(self) -> EngineState:
        return self._state

    @property
    def channel(self) -> EngineChannel:
        """The channel, for the adapters that were injected with it.

        Raises rather than returning ``None``: a caller holding an absent channel would
        discover it on the first request, which is the worst moment.
        """
        if self._channel is None:
            raise EngineStartupError(
                EngineFailure(EngineFailureKind.TRANSPORT_ERROR, "channel_not_established")
            )
        return self._channel

    @property
    def device(self) -> DeviceReport | None:
        return self._device

    @property
    def restarts(self) -> int:
        return self._restarts

    # -- lifecycle ---------------------------------------------------------------------

    async def start(self, deadline: Deadline) -> DeviceReport:
        """Spawn (or attach), connect, handshake. Raises ``EngineStartupError`` to refuse boot.

        Under attach the spawn is skipped and nothing else changes: the connect retry loop, the
        handshake, and the reconciliation the caller performs on the returned report are the same
        gate either way. What is lost is **restart** — there is no child handle to watch, so a
        peer engine's death is noticed when a call fails rather than when a process exits, and
        bringing it back is the orchestrator's job.
        """
        self._transition(EngineState.SPAWNING)
        started_ns = self._clock.now_ns()
        try:
            if self._spawns:
                await self._spawn()
            self._transition(EngineState.HANDSHAKING)
            channel = await self._connect(deadline)
            report = await self._handshake(channel, deadline)
        except EngineStartupError:
            self._transition(EngineState.FAILED)
            raise
        self._device = report
        self._channel = channel
        self._metrics.histogram(HANDSHAKE_SECONDS, {}, _HANDSHAKE_BUCKETS).observe(
            (self._clock.now_ns() - started_ns) / 1e9
        )
        self._transition(EngineState.DEVICE_READY)
        self._watch = asyncio.create_task(self._watch_process())
        self._log.info(
            "engine_ready",
            component=COMPONENT,
            compute_capability=report.compute_capability,
            allocatable_bytes=int(report.allocatable_bytes),
        )
        return report

    async def stop(self, deadline: Deadline) -> None:
        """SIGTERM, then kill at the deadline.

        A hung engine must not hold the shutdown open. The process is exiting either way and
        every device byte goes with it, so the graceful attempt is an optimisation.
        """
        self._transition(EngineState.DRAINING)
        if self._watch is not None:
            self._watch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watch
            self._watch = None
        if self._channel is not None:
            await self._channel.aclose()
            self._channel = None
        await self._terminate(deadline)
        self._cleanup_socket()
        self._transition(EngineState.ABSENT)

    def mark_serving(self) -> None:
        """Called once a model reaches ``READY``. Only ``SERVING`` admits work."""
        if self._state is EngineState.DEVICE_READY:
            self._transition(EngineState.SERVING)

    async def restart(self, deadline: Deadline) -> DeviceReport:
        """Bounded. Exhausting the budget is ``FAILED``, not another attempt.

        The new engine starts with a fresh ledger built from a fresh probe. The old leases are
        abandoned rather than released — the memory they described died with the process, and a
        ledger carried across a restart would describe bytes nobody owns.
        """
        if not self._spawns:
            # Attach mode: there is no child to bring back. Reconnecting would be the honest
            # action *if* the peer had been restarted by its orchestrator, but this supervisor
            # cannot know that, and a `start()` that reconnects to the same dead socket would
            # burn the restart budget presenting a connect timeout as an engine failure. Fail
            # closed and stay LOST — admission is already refusing, and the orchestrator owns
            # recovery.
            self._transition(EngineState.LOST)
            raise EngineStartupError(
                EngineFailure(EngineFailureKind.SPAWN_FAILED, "attach_mode_cannot_restart_peer")
            )
        if self._restarts >= self._policy.restart_max_attempts:
            self._transition(EngineState.FAILED)
            raise EngineStartupError(
                EngineFailure(EngineFailureKind.RESTART_EXHAUSTED, f"{self._restarts}_attempts")
            )
        self._restarts += 1
        self._metrics.counter(RESTARTS, {"reason": "lost"}).inc()
        backoff = Millis(int(self._policy.restart_backoff) * (2 ** (self._restarts - 1)))
        self._log.warning(
            "engine_restarting",
            component=COMPONENT,
            attempt=self._restarts,
            backoff_ms=int(backoff),
        )
        await self._clock.sleep(backoff)
        with contextlib.suppress(Exception):
            await self._terminate(Deadline.after(self._clock, Millis(1_000)))
        return await self.start(deadline)

    def reconcile(self, report: DeviceReport, configured_total: int) -> None:
        """The boot gate. Refuses when the device is smaller than the configuration claims.

        Called by ``bootstrap`` because only ``bootstrap`` holds the settings. Separated from
        ``start`` so the supervisor stays testable without a ``Settings`` tree, and so the
        refusal is visible at the composition root where the number came from.

        **The check is deliberately one-sided, and the log line is why that is safe.** A device
        larger than configured is not an error — the budget is a policy decision, not a
        measurement, and it stays stated rather than derived so it cannot change under review.
        But it is also not free: the difference is memory the runtime will never hand out, and
        with nothing recorded it is invisible. The configuration in ``config/base.toml``
        describes a 112 GB DGX Spark; booting it unchanged on the ~150 GB H200 leaves roughly a
        third of the device unused and says nothing. So every boot records what was measured,
        what was configured, and the gap between them.
        """
        measured = int(report.allocatable_bytes)
        floor = configured_total * (1.0 - self._policy.allocatable_tolerance_pct / _PERCENT)
        if measured < floor:
            self._transition(EngineState.FAILED)
            raise EngineStartupError(
                EngineFailure(
                    EngineFailureKind.INSUFFICIENT_MEMORY,
                    f"measured_{measured}_below_{int(floor)}",
                )
            )
        self._log.info(
            "engine_reconciled",
            component=COMPONENT,
            measured_bytes=measured,
            configured_bytes=configured_total,
            # Signed on purpose: negative means the device is smaller than configured but
            # still inside tolerance, which is worth seeing rather than clamping to zero.
            unbudgeted_bytes=measured - configured_total,
        )

    # -- health ------------------------------------------------------------------------

    async def probe(self, kind: ProbeKind) -> Probe:
        if kind is ProbeKind.STARTUP:
            return (
                probes.ok(self._clock, probes.READY)
                if self._state.holds_device_memory
                else probes.failing(self._clock, probes.STARTING)
            )
        if kind is ProbeKind.LIVENESS:
            # The API process is fine even when the engine is LOST, and it is doing exactly
            # the right thing — restarting. A liveness failure here would have an orchestrator
            # kill the process that owns the recovery.
            return probes.ok(self._clock, probes.RUNNING)
        if self._state is EngineState.SERVING:
            return probes.ok(self._clock, probes.READY)
        if self._state is EngineState.DEVICE_READY:
            # The state is the *code*, not a fact: a Fact is a number, and "why is this not
            # ready" is exactly what a stable code is for.
            return probes.failing(self._clock, probes.NOT_READY)
        return probes.failing(self._clock, self._state.value, restarts=self._restarts)

    # -- internals ---------------------------------------------------------------------

    async def _spawn(self) -> None:
        env = dict(os.environ)
        env["SPARK_ENGINE_ADDRESS"] = address_to_str(self._address)
        try:
            self._process = await asyncio.create_subprocess_exec(*self._argv, env=env)
        except OSError as exc:
            raise EngineStartupError(
                EngineFailure(EngineFailureKind.SPAWN_FAILED, str(exc))
            ) from exc

    async def _connect(self, deadline: Deadline) -> UnixChannel:
        """Retry until the engine binds, or the deadline arrives.

        A retry loop rather than a single attempt: the child has to reach its own bind, and the
        race between spawn and connect is normal rather than exceptional.
        """
        attempt_deadline = deadline.earliest(
            Deadline.after(self._clock, self._policy.handshake_timeout)
        )
        while not attempt_deadline.expired(self._clock):
            try:
                channel = await UnixChannel.connect(self._address, self._clock)
            except Exception:
                if self._process is not None and self._process.returncode is not None:
                    raise EngineStartupError(
                        EngineFailure(
                            EngineFailureKind.SPAWN_FAILED,
                            f"exited_{self._process.returncode}",
                        )
                    ) from None
                await self._clock.sleep(Millis(50))
                continue
            self._secure_socket()
            return channel
        raise EngineStartupError(
            EngineFailure(EngineFailureKind.HANDSHAKE_TIMEOUT, "connect_timeout")
        )

    async def _handshake(self, channel: UnixChannel, deadline: Deadline) -> DeviceReport:
        reply = await channel.call(
            Frame(correlation="handshake", kind=FrameKind.HANDSHAKE),
            deadline.earliest(Deadline.after(self._clock, self._policy.handshake_timeout)),
        )
        if reply.kind is FrameKind.ERROR:
            raise EngineStartupError(
                EngineFailure(
                    EngineFailureKind.CAPABILITY_MISMATCH,
                    str(reply.payload.get("detail", "handshake_refused")),
                )
            )
        return DeviceReport.from_payload(reply.payload)

    async def _watch_process(self) -> None:
        """Notice death and transition to ``LOST``.

        Only observes. Restart is the caller's decision because it needs the deadline and the
        settings, and a supervisor that restarted on its own schedule would race the shutdown
        path trying to stop it.
        """
        process = self._process
        if process is None:
            return
        with contextlib.suppress(asyncio.CancelledError):
            code = await process.wait()
            if self._state in {EngineState.DRAINING, EngineState.ABSENT}:
                return
            self._transition(EngineState.LOST)
            self._log.error(
                "engine_lost",
                component=COMPONENT,
                exit_code=code,
                note="admission_fails_closed_until_restart",
            )

    async def _terminate(self, deadline: Deadline) -> None:
        process = self._process
        if process is None or process.returncode is not None:
            self._process = None
            return
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        timer = asyncio.ensure_future(self._clock.sleep(deadline.remaining(self._clock)))
        waiter = asyncio.ensure_future(process.wait())
        try:
            done, _ = await asyncio.wait({waiter, timer}, return_when=asyncio.FIRST_COMPLETED)
            if waiter not in done:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        finally:
            for task in (waiter, timer):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._process = None

    def _secure_socket(self) -> None:
        if isinstance(self._address, str):
            with contextlib.suppress(OSError):
                # PTH101: a socket node, not a directory tree.
                os.chmod(self._address, _SOCKET_MODE)  # noqa: PTH101

    def _cleanup_socket(self) -> None:
        # Only the process that created the socket may remove it. Under attach the socket
        # belongs to the engine container, which is still running and still listening on it —
        # unlinking it here would leave a live engine unreachable to every later connect, and
        # the symptom would be a connect timeout on the *next* boot rather than an error now.
        if not self._spawns:
            return
        if isinstance(self._address, str):
            with contextlib.suppress(OSError):
                Path(self._address).unlink(missing_ok=True)

    def _transition(self, to: EngineState) -> None:
        before = self._state
        self._state = to
        # A per-state gauge rather than one gauge carrying the state as a value: a gauge whose
        # value encodes an enum cannot be summed, averaged or alerted on usefully.
        for state in EngineState:
            self._metrics.gauge(STATE_GAUGE, {"state": state.value}).set(1 if state is to else 0)
        if before is not to:
            self._log.info(
                "engine_state", component=COMPONENT, from_state=before.value, to_state=to.value
            )


def address_to_str(address: str | tuple[str, int]) -> str:
    return address if isinstance(address, str) else f"{address[0]}:{address[1]}"


def parse_address(raw: str) -> str | tuple[str, int]:
    """Inverse of :func:`address_to_str`, for the child reading its environment."""
    if ":" in raw and not raw.startswith("/") and "\\" not in raw:
        host, _, port = raw.rpartition(":")
        return (host, int(port))
    return raw
