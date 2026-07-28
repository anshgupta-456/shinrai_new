"""A fake engine as a **real spawnable process**, for the supervisor tests.

A module rather than a string passed to ``python -c``. The string version worked and was a
liability: it is invisible to the formatter, invisible to the linter, invisible to the type
checker, and a search-and-replace across the test file silently rewrote its interior. A file
is checked by everything that checks the rest of the tree.

Serves the production ``FrameHandler`` over the production transport. Only the device is
fabricated, and its allocatable figure is read from the environment so a test can drive the
handshake reconciliation gate either way.
"""

from __future__ import annotations

import asyncio
import os
from typing import Final

from spark_engine.bootstrap import address_from_env
from spark_engine.ipc.server import FrameHandler, run_until_cancelled, serve

from spark.common.clock import SystemClock
from spark.common.units import Bytes, Millis
from spark.interfaces.engine import DeviceReport
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.observability.metrics import NullMetricsSink

ALLOCATABLE_ENV: Final = "SPARK_TEST_ALLOCATABLE"
DEFAULT_ALLOCATABLE: Final = 112_000_000_000


def device_report() -> DeviceReport:
    """A plausible DGX Spark, with allocatable overridable by the test."""
    return DeviceReport(
        compute_capability="sm_121",
        architecture="aarch64",
        driver_version="fake-580.00",
        cuda_version="fake-13.0",
        allocatable_bytes=Bytes(int(os.environ.get(ALLOCATABLE_ENV, DEFAULT_ALLOCATABLE))),
        bandwidth_bytes_per_second=Bytes(273_000_000_000),
        unified_memory_coherent=True,
    )


async def main() -> None:
    clock = SystemClock()
    budget = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=Bytes(1 << 34),
            reserve_bytes=Bytes(1 << 30),
            kv_pool_bytes=Bytes(1 << 33),
            lease_ttl=Millis(60_000),
            max_leases=64,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=100.0,
        ),
        clock,
        NullMetricsSink(),
    )
    handler = FrameHandler(budget, clock, device=device_report())
    await run_until_cancelled(await serve(address_from_env(), handler))


if __name__ == "__main__":
    asyncio.run(main())
