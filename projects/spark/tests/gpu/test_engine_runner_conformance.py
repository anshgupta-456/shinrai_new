"""``EngineRunner`` against the shared conformance suite. All 19 checks.

This file is the fix for the process failure that let seven ABI violations ship. The runner
had bespoke tests — a streaming test, a cancellation test — and they passed while it reported
the KV pool as its weight footprint, accepted any digest it was handed, produced tokens for a
request that was already cancelled, overran a one-token ceiling, ignored an expired deadline
and reported zero KV capacity so ``kv_saturated`` was permanently true.

None of those are exotic. Every one is a check that already existed and was simply never run
against this class. *A behaviour that is not conformance-tested is not part of the ABI* — and a
runner that has not run the suite is not a runner, whatever its own tests say.

Not marked ``gpu``: it needs no device, and the whole point is that it runs on every commit.
"""

from __future__ import annotations

from tests.gpu.conftest import ENGINE_DESCRIPTION, WEIGHT_BYTES, build_engine_runner

from spark.common.clock import SystemClock
from spark.plugins.conformance import CHECKS, Subject, run_conformance


async def test_the_engine_runner_passes_the_whole_conformance_suite() -> None:
    clock = SystemClock()

    async def build() -> object:
        # A fresh runner per subject build: `load_is_idempotent` and
        # `load_refuses_a_foreign_digest` each need one whose load state they own.
        return build_engine_runner(clock)

    report = await run_conformance(
        Subject(
            name="EngineRunner",
            build=build,  # type: ignore[arg-type]  # Subject.build is a runner factory
            declares=ENGINE_DESCRIPTION,
            declared_bytes=WEIGHT_BYTES,
            clock=clock,
        )
    )

    assert report.passed, report.summary()
    assert len(report.results) == len(CHECKS), "the suite must run in full, not in part"
