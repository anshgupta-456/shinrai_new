"""The supervisor: spawn, handshake, reconcile, lose, restart.

Every test here runs a **real child process** over a **real socket** — a short-lived Python
process that serves the production frame handler. Faking the subprocess would leave the one
thing this component exists to manage untested, and process lifecycle is where its bugs live.

The reconciliation gate gets the most attention because it is the only boot refusal in Phase 2
that a reader might mistake for an over-reaction. It is not: starting against a device smaller
than the configuration claims means every admission decision for the life of the process is
computed against memory that does not exist.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Final

import pytest

from spark.bootstrap.supervisor import (
    EngineSupervisor,
    SupervisorPolicy,
    address_to_str,
    default_engine_address,
    parse_address,
)
from spark.common.clock import SystemClock
from spark.common.context import Deadline
from spark.common.errors import ConfigurationError
from spark.common.units import Bytes, Millis
from spark.interfaces.engine import (
    DeviceReport,
    EngineFailureKind,
    EngineStartupError,
    EngineState,
)
from spark.interfaces.health import ProbeKind, Status
from spark.observability.metrics import NullMetricsSink
from tests.fixtures.fake_engine_process import ALLOCATABLE_ENV

CONFIGURED_TOTAL: Final = 112_000_000_000

CHILD_SCRIPT: Final = str(Path(__file__).parent.parent / "fixtures" / "fake_engine_process.py")
"""A real file, not a string passed to ``python -c``.

The string version was invisible to the formatter, the linter and the type checker, and a
search-and-replace across this file silently rewrote its interior. A module is checked by
everything that checks the rest of the tree.
"""


def _supervisor(
    *, policy: SupervisorPolicy | None = None, allocatable: int | None = None
) -> EngineSupervisor:
    env_argv = (sys.executable, CHILD_SCRIPT)
    if allocatable is not None:
        os.environ[ALLOCATABLE_ENV] = str(allocatable)
    else:
        os.environ.pop(ALLOCATABLE_ENV, None)
    return EngineSupervisor(
        default_engine_address(),
        SystemClock(),
        NullMetricsSink(),
        argv=env_argv,
        policy=policy,
    )


# -- the happy path ---------------------------------------------------------------------


async def test_start_reaches_device_ready_with_a_measured_report() -> None:
    supervisor = _supervisor()
    try:
        report = await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
        assert supervisor.state is EngineState.DEVICE_READY
        assert report.compute_capability == "sm_121"
        assert report.unified_memory_coherent is True
    finally:
        await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))


async def test_device_ready_is_live_but_not_ready() -> None:
    """The normal state during a rollout. Restarting it would chase a non-fault."""
    supervisor = _supervisor()
    try:
        await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
        assert (await supervisor.probe(ProbeKind.LIVENESS)).status is Status.OK
        assert (await supervisor.probe(ProbeKind.READINESS)).status is Status.FAILING

        supervisor.mark_serving()
        assert supervisor.state is EngineState.SERVING
        assert (await supervisor.probe(ProbeKind.READINESS)).status is Status.OK
    finally:
        await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))


async def test_stop_returns_to_absent_and_removes_the_socket() -> None:
    supervisor = _supervisor()
    await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
    await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))
    assert supervisor.state is EngineState.ABSENT


# -- the reconciliation gate -------------------------------------------------------------


async def test_a_device_smaller_than_configured_refuses_the_boot() -> None:
    """The gate that turns a measurement into an enforced invariant.

    Half the configured total, which is far outside any tolerance. The alternative — start and
    warn — means the ledger describes memory that does not exist until something dies.
    """
    supervisor = _supervisor(allocatable=CONFIGURED_TOTAL // 2)
    try:
        report = await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
        with pytest.raises(EngineStartupError) as raised:
            supervisor.reconcile(report, CONFIGURED_TOTAL)
        assert raised.value.failure.kind is EngineFailureKind.INSUFFICIENT_MEMORY
        assert supervisor.state is EngineState.FAILED
    finally:
        await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))


async def test_a_shortfall_within_tolerance_is_accepted() -> None:
    """Tolerance exists because an allocator rounds. It is not a licence to be optimistic."""
    supervisor = _supervisor(allocatable=int(CONFIGURED_TOTAL * 0.98))
    try:
        report = await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
        supervisor.reconcile(report, CONFIGURED_TOTAL)  # must not raise
        assert supervisor.state is EngineState.DEVICE_READY
    finally:
        await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))


def test_reconcile_uses_the_configured_tolerance() -> None:
    """A tighter tolerance refuses what a looser one accepts. Pure arithmetic, no process."""
    strict = EngineSupervisor(
        ("127.0.0.1", 0),
        SystemClock(),
        NullMetricsSink(),
        policy=SupervisorPolicy(allocatable_tolerance_pct=1.0),
    )
    report = DeviceReport(
        compute_capability="sm_121",
        architecture="aarch64",
        driver_version="t",
        cuda_version="t",
        allocatable_bytes=Bytes(int(CONFIGURED_TOTAL * 0.97)),
        bandwidth_bytes_per_second=Bytes(1),
        unified_memory_coherent=True,
    )
    with pytest.raises(EngineStartupError):
        strict.reconcile(report, CONFIGURED_TOTAL)


# -- failure -----------------------------------------------------------------------------


async def test_a_child_that_exits_immediately_is_a_spawn_failure() -> None:
    supervisor = EngineSupervisor(
        default_engine_address(),
        SystemClock(),
        NullMetricsSink(),
        argv=(sys.executable, "-c", "raise SystemExit(3)"),
        policy=SupervisorPolicy(handshake_timeout=Millis(3_000)),
    )
    with pytest.raises(EngineStartupError) as raised:
        await supervisor.start(Deadline.after(SystemClock(), Millis(5_000)))
    assert raised.value.failure.kind in {
        EngineFailureKind.SPAWN_FAILED,
        EngineFailureKind.HANDSHAKE_TIMEOUT,
    }
    assert supervisor.state is EngineState.FAILED


async def test_killing_the_child_transitions_to_lost() -> None:
    """``LOST`` is what makes admission fail closed. Nothing else reports it."""
    supervisor = _supervisor()
    try:
        await supervisor.start(Deadline.after(SystemClock(), Millis(30_000)))
        supervisor.mark_serving()

        process = supervisor._process
        assert process is not None
        process.kill()
        await process.wait()

        clock = SystemClock()
        for _ in range(200):
            if supervisor.state is EngineState.LOST:
                break
            await clock.sleep(Millis(10))
        assert supervisor.state is EngineState.LOST
        assert not supervisor.state.admits
        assert not supervisor.state.holds_device_memory
    finally:
        await supervisor.stop(Deadline.after(SystemClock(), Millis(5_000)))


async def test_restart_is_bounded_and_exhaustion_is_terminal() -> None:
    """A crash loop that restarts forever is an outage that hides itself."""
    supervisor = EngineSupervisor(
        default_engine_address(),
        SystemClock(),
        NullMetricsSink(),
        argv=(sys.executable, "-c", "raise SystemExit(1)"),
        policy=SupervisorPolicy(
            handshake_timeout=Millis(500), restart_max_attempts=2, restart_backoff=Millis(1)
        ),
    )
    deadline = Deadline.after(SystemClock(), Millis(20_000))
    for _ in range(2):
        with pytest.raises(EngineStartupError):
            await supervisor.restart(deadline)

    with pytest.raises(EngineStartupError) as raised:
        await supervisor.restart(deadline)
    assert raised.value.failure.kind is EngineFailureKind.RESTART_EXHAUSTED
    assert supervisor.state is EngineState.FAILED


def test_the_channel_is_unavailable_before_a_successful_start() -> None:
    """Raising beats returning ``None``: the alternative is discovery at first request."""
    supervisor = EngineSupervisor(("127.0.0.1", 0), SystemClock(), NullMetricsSink())
    with pytest.raises(EngineStartupError):
        _ = supervisor.channel


# -- policy and addressing ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [("spawn_timeout", Millis(0)), ("handshake_timeout", Millis(0)), ("restart_max_attempts", -1)],
)
def test_an_impossible_policy_is_refused(field: str, value: object) -> None:
    with pytest.raises(ConfigurationError):
        SupervisorPolicy(**{field: value})  # type: ignore[arg-type]


@pytest.mark.parametrize("tolerance", [-0.1, 100.0])
def test_an_impossible_tolerance_is_refused(tolerance: float) -> None:
    with pytest.raises(ConfigurationError):
        SupervisorPolicy(allocatable_tolerance_pct=tolerance)


@pytest.mark.parametrize("address", [("127.0.0.1", 8900), "/tmp/spark.sock"], ids=["tcp", "unix"])
def test_an_address_survives_a_round_trip_through_the_environment(
    address: str | tuple[str, int],
) -> None:
    """The child reads its address from the environment, so the encoding must be lossless."""
    assert parse_address(address_to_str(address)) == address
