"""A fake engine that serves the **real** dispatch path over a real socket.

The point of this fixture is what it does *not* fake. It runs the production
``FrameHandler``, the production framing, the production transport and a real
``InMemoryBudgetManager`` — everything except the device. So a test that passes against it
has exercised the actual serialisation, correlation, cancellation and error paths, not a
mock of them.

That is what makes the process boundary testable on a machine with no GPU, and it is why
the boundary can be a deployment detail rather than an architectural one: the same contract
suite runs on both sides of it.
"""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from spark_engine.ipc.server import FrameHandler, serve

from spark.bootstrap.channel import UnixChannel, is_unix_socket_supported
from spark.common.clock import Clock, SystemClock
from spark.common.units import Bytes, Millis
from spark.interfaces.engine import DeviceReport
from spark.interfaces.memory import MemoryBudgetManager
from spark.interfaces.runner import ModelRunner
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink

FAKE_DEVICE = DeviceReport(
    compute_capability="sm_121",
    architecture="aarch64",
    driver_version="fake-580.00",
    cuda_version="fake-13.0",
    allocatable_bytes=Bytes(112_000_000_000),
    bandwidth_bytes_per_second=Bytes(273_000_000_000),
    unified_memory_coherent=True,
)
"""Deliberately the *configured* figures, so a test that wants the reconciliation gate to
fire has to say so explicitly rather than tripping it by accident."""


def _address() -> str | tuple[str, int]:
    """A loopback port on Windows, a socket path elsewhere.

    Windows has no asyncio AF_UNIX. Falling back to TCP loopback here is the difference
    between these tests running on the dev machine and being deferred to the box.
    """
    if is_unix_socket_supported():
        return str(Path(tempfile.gettempdir()) / f"spark-test-{uuid.uuid4().hex[:8]}.sock")
    return ("127.0.0.1", 0)


def default_budget(clock: Clock) -> InMemoryBudgetManager:
    """The same authority the API process uses in Phase 1, serving from the engine side."""
    return InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=Bytes(16 * 1024**3),
            reserve_bytes=Bytes(2 * 1024**3),
            kv_pool_bytes=Bytes(10 * 1024**3),
            lease_ttl=Millis(60_000),
            max_leases=100,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=60.0,
        ),
        clock,
        NullMetricsSink(),
    )


@dataclass
class FakeEngine:
    """A running engine: a bound server, and a channel connected to it."""

    server: asyncio.AbstractServer
    channel: UnixChannel
    handler: FrameHandler
    budget: MemoryBudgetManager
    address: str | tuple[str, int]

    async def aclose(self) -> None:
        await self.channel.aclose()
        self.server.close()
        with contextlib.suppress(Exception):
            await self.server.wait_closed()

    async def sever(self) -> None:
        """Drop the connection without a clean close, as a crashed engine would.

        Distinct from ``aclose``: a graceful shutdown and a death look different to the
        client, and the failure-handling tests need the second one.
        """
        self.server.close()
        with contextlib.suppress(Exception):
            await self.server.wait_closed()
        for transport in getattr(self.server, "_transports", ()):  # pragma: no cover
            with contextlib.suppress(Exception):
                transport.abort()


async def start_fake_engine(
    *,
    clock: Clock | None = None,
    budget: MemoryBudgetManager | None = None,
    runner: ModelRunner | None = None,
    device: DeviceReport = FAKE_DEVICE,
) -> FakeEngine:
    """Bind the real handler on a real socket and connect to it."""
    the_clock = clock if clock is not None else SystemClock()
    the_budget = budget if budget is not None else default_budget(the_clock)
    handler = FrameHandler(the_budget, the_clock, device=device, runner=runner)

    address = _address()
    server = await serve(address, handler)
    bound = _bound_address(server, address)
    channel = await UnixChannel.connect(bound, the_clock)
    return FakeEngine(
        server=server, channel=channel, handler=handler, budget=the_budget, address=bound
    )


def _bound_address(
    server: asyncio.AbstractServer, requested: str | tuple[str, int]
) -> str | tuple[str, int]:
    """Resolve port 0 to the port the OS actually assigned."""
    if isinstance(requested, str):
        return requested
    # `sockets` is absent from `AbstractServer` in typeshed but present on every
    # concrete server asyncio returns. Cast rather than suppress, so the escape hatch
    # is one expression wide instead of silencing the whole line.
    sockets: Any = cast("Any", server).sockets
    host, port = sockets[0].getsockname()[:2]
    return (host, port)
