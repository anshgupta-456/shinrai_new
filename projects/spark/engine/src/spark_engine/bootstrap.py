"""The engine process composition root.

Phase 2 M2 wires the transport, the authority and a runner. **The device and the CUDA
budget are M3**; until then this boots against whatever authority and runner it is handed,
which is what lets the fake engine in ``tests/fixtures/engine.py`` reuse the entire real
dispatch path rather than reimplementing it.

The device leaf is behind its own Protocol, and it **fails closed**: a probe that cannot
measure raises, the process exits, and the supervisor reports a spawn failure. The one thing
this file must never do is start against an invented device.
"""

from __future__ import annotations

import asyncio
import os
from typing import Final

from spark.common.clock import Clock, SystemClock
from spark.common.units import Bytes, Millis
from spark.interfaces.engine import DeviceReport
from spark.interfaces.memory import MemoryBudgetManager
from spark.interfaces.runner import ModelRunner
from spark_engine.ipc.server import FrameHandler, run_until_cancelled, serve

ADDRESS_ENV: Final = "SPARK_ENGINE_ADDRESS"

DEVICE_OVERRIDE_ENV: Final = "SPARK_ENGINE_DEVICE"
"""A JSON ``DeviceReport``, for hosts with no GPU.

Deliberately awkward. The point is that running without a device is a decision visible in the
environment rather than a fallback hidden in an exception handler."""

_RESERVE_FRACTION: Final = 0.054
"""6 GB of a 112 GB device: the safety margin that is never allocated."""

_KV_FRACTION: Final = 0.536
"""60 GB of a 112 GB device. Provisional — M5b adopts the engine's real pre-allocated
figure, and this only has to be sane until then."""


def address_from_env() -> str | tuple[str, int]:
    """Read the address the supervisor assigned.

    No default. An engine that picks its own address when the environment is unset would bind
    somewhere the supervisor is not looking, and present as a connect timeout rather than as
    the configuration error it is.
    """
    raw = os.environ.get(ADDRESS_ENV)
    if not raw:
        raise RuntimeError(f"{ADDRESS_ENV} is not set; the supervisor assigns it")
    if ":" in raw and not raw.startswith("/") and "\\" not in raw:
        host, _, port = raw.rpartition(":")
        return (host, int(port))
    return raw


async def boot(
    *,
    budget: MemoryBudgetManager,
    device: DeviceReport,
    clock: Clock | None = None,
    runner: ModelRunner | None = None,
    address: str | tuple[str, int] | None = None,
) -> None:
    """Bind and serve until cancelled."""
    handler = FrameHandler(
        budget, clock if clock is not None else SystemClock(), device=device, runner=runner
    )
    server = await serve(address if address is not None else address_from_env(), handler)
    await run_until_cancelled(server)


async def main() -> None:
    """The real entrypoint. Measures the device, then serves.

    **Nothing here invents a device.** ``NvmlDeviceProbe`` raises when it cannot measure, and
    that exception is allowed to reach the top and kill the process. The supervisor sees the
    child exit and reports ``SPAWN_FAILED``, which is the honest outcome: a runtime that
    cannot measure its GPU has no business admitting work against one.

    A host with no GPU that nonetheless wants to run the engine sets ``SPARK_ENGINE_DEVICE``
    to a JSON device report and gets :class:`StaticDeviceProbe`. That is deliberately awkward
    and deliberately explicit — the fabrication is a decision someone made, visible in the
    environment, rather than a silent fallback inside an exception handler.
    """
    import json  # noqa: PLC0415 — one call, on the boot path

    from spark.common.clock import SystemClock  # noqa: PLC0415
    from spark.interfaces.engine import DeviceReport  # noqa: PLC0415
    from spark.memory.budget import BudgetPolicy  # noqa: PLC0415
    from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel  # noqa: PLC0415
    from spark.observability.metrics import NullMetricsSink  # noqa: PLC0415
    from spark_engine.device import DeviceProbe, NvmlDeviceProbe, StaticDeviceProbe  # noqa: PLC0415
    from spark_engine.memory import CudaBudgetManager  # noqa: PLC0415

    clock = SystemClock()

    probe: DeviceProbe
    override = os.environ.get(DEVICE_OVERRIDE_ENV)
    probe = (
        StaticDeviceProbe(DeviceReport.from_payload(json.loads(override)))
        if override
        else NvmlDeviceProbe()
    )
    device = probe.probe()

    # Sized from the *measured* device, not from a configured constant. The supervisor
    # re-checks this against `total_device_bytes` at the handshake and refuses the boot if the
    # two disagree beyond tolerance.
    policy = BudgetPolicy(
        total_device_bytes=device.allocatable_bytes,
        reserve_bytes=Bytes(int(int(device.allocatable_bytes) * _RESERVE_FRACTION)),
        kv_pool_bytes=Bytes(int(int(device.allocatable_bytes) * _KV_FRACTION)),
        lease_ttl=Millis(60_000),
        max_leases=4096,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=60.0,
    )
    budget = CudaBudgetManager(policy, clock, NullMetricsSink())
    await budget.start()

    # No runner is bound yet: M4 loads a model, and until then the engine serves the budget
    # authority and refuses runner frames with `no_runner_resident`. That is the correct
    # answer, and it is what lets the API process reserve weight bytes before a load exists.
    del KVTerms, TwoTermKVCostModel
    await boot(budget=budget, device=device, clock=clock, runner=None)


if __name__ == "__main__":
    asyncio.run(main())
