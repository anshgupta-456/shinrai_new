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
    """The real entrypoint. Refuses to run until M3 supplies a device and an authority.

    Failing loudly rather than serving against a placeholder budget: an engine that answered
    ``RESERVE`` from a ledger with no device behind it is the advisory-ledger defect with a
    process boundary added for authenticity.
    """
    raise SystemExit(
        "spark_engine has no device authority yet: CudaBudgetManager and DeviceProbe are M3. "
        "For tests, use tests/fixtures/engine.py, which serves the real dispatch path."
    )


if __name__ == "__main__":
    asyncio.run(main())
