"""The engine process composition root.

Phase 2 M2 wires the transport, the authority and a runner. **The device and the CUDA
budget are M3**; until then this boots against whatever authority and runner it is handed,
which is what lets the fake engine in ``tests/fixtures/engine.py`` reuse the entire real
dispatch path rather than reimplementing it.

There is no ``DeviceProbe`` here yet, and no import of any GPU library. That absence is
enforced: the engine distribution may import ``spark.interfaces`` and ``spark.common`` and
nothing else in ``spark``, and M3 adds the device leaf behind its own Protocol.
"""

from __future__ import annotations

import asyncio
import os
from typing import Final

from spark.common.clock import Clock, SystemClock
from spark.interfaces.engine import DeviceReport
from spark.interfaces.memory import MemoryBudgetManager
from spark.interfaces.runner import ModelRunner
from spark_engine.ipc.server import FrameHandler, run_until_cancelled, serve

ADDRESS_ENV: Final = "SPARK_ENGINE_ADDRESS"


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
    """The real entrypoint for the engine.
    
    Wires the mock CudaBudgetManager, DeviceProbe, and EngineRunner.
    """
    from spark.common.clock import SystemClock
    from spark_engine.device import DeviceProbe
    from spark_engine.memory import CudaBudgetManager
    from spark_engine.runner import EngineRunner

    clock = SystemClock()
    probe = DeviceProbe()
    device_report = probe.probe()

    budget = CudaBudgetManager(allocatable_bytes=device_report.allocatable_bytes, clock=clock)
    runner = EngineRunner(clock=clock, budget=budget)

    await boot(budget=budget, device=device_report, clock=clock, runner=runner)


if __name__ == "__main__":
    asyncio.run(main())
