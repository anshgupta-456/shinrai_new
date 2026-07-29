"""Engine internals that the shared suites cannot reach.

The conformance suite covers the runner's ABI and the contract suite covers the budget's
Protocol. What is left is the engine-specific behaviour neither can see: the KV ceiling
adopted from a load, and the device probe.

Both of the things tested here shipped broken and neither was caught, so each test names the
defect it exists to prevent rather than only the property it asserts.

Not marked ``gpu``: none of it needs a device. The device probe is tested *without* one on
purpose — refusing to measure is the behaviour that matters.
"""

from __future__ import annotations

import sys
import types
from typing import Any, Final

import pytest

from spark.common.clock import SystemClock
from spark.common.units import Bytes
from spark.interfaces.engine import DeviceReport
from spark.observability.metrics import NullMetricsSink
from spark_engine.device import (
    DeviceProbeError,
    NvmlDeviceProbe,
    StaticDeviceProbe,
    host_architecture,
)
from spark_engine.memory import CudaBudgetManager
from tests.gpu.conftest import engine_policy

CONFIGURED_KV: Final = Bytes(10 * 1024**3)


def _budget() -> CudaBudgetManager:
    return CudaBudgetManager(engine_policy(), SystemClock(), NullMetricsSink())


# -- the KV ceiling ----------------------------------------------------------------------


def test_adopt_kv_capacity_clamps_to_the_engines_report() -> None:
    """The engine holds less than configured, so the ceiling drops to what it holds.

    Otherwise admission grants work into blocks that do not exist, and the engine dies on an
    allocation the ledger believed it had prevented.
    """
    reported = Bytes(6 * 1024**3)
    assert _budget().adopt_kv_capacity(reported) == reported


def test_adopt_kv_capacity_never_grows_the_budget() -> None:
    """The defect this method shipped with, asserted directly.

    The previous implementation *added* the reported figure to the allocatable total, so one
    handshake turned a 1 KB device into a 1 GB one. A generous engine must not be able to
    inflate a budget the operator sized deliberately.
    """
    budget = _budget()
    adopted = budget.adopt_kv_capacity(Bytes(999 * 1024**3))
    assert adopted == CONFIGURED_KV
    assert budget.adopted_kv_capacity == CONFIGURED_KV


def test_adopting_is_idempotent() -> None:
    """A reload must not compound. Two handshakes are the same ceiling as one."""
    budget = _budget()
    first = budget.adopt_kv_capacity(Bytes(4 * 1024**3))
    second = budget.adopt_kv_capacity(Bytes(4 * 1024**3))
    assert first == second


def test_no_ceiling_is_adopted_before_a_load() -> None:
    """``None`` rather than a default, so "not yet measured" is distinguishable."""
    assert _budget().adopted_kv_capacity is None


@pytest.mark.parametrize(
    ("reported_gib", "expected"),
    [(10, 0.0), (5, 0.5), (0, 1.0), (20, 0.0)],
    ids=["exact", "half", "nothing", "more_than_configured"],
)
def test_kv_shortfall_ratio(reported_gib: int, expected: float) -> None:
    """Reported, not acted on: the tolerance that decides what to do lives with the caller."""
    ratio = _budget().kv_shortfall_ratio(Bytes(reported_gib * 1024**3))
    assert ratio == pytest.approx(expected)


# -- the device probe --------------------------------------------------------------------


def test_a_probe_that_cannot_measure_raises() -> None:
    """**The most important test in this file.**

    The probe once caught every exception and returned a hardcoded 128 GB DGX Spark. That
    defeated the supervisor's handshake gate on exactly the machines the gate protects, and
    the runtime would boot and admit work against a device that does not exist.

    On this machine ``pynvml`` is absent, so this is the real path, not a simulation.
    """
    with pytest.raises(DeviceProbeError, match="pynvml is not installed"):
        NvmlDeviceProbe().probe()


def test_a_probe_whose_nvml_fails_raises_rather_than_inventing_a_device() -> None:
    """The other half: NVML present, device absent or broken."""
    nvml = types.ModuleType("pynvml")

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("NVML: no device")

    for name in ("nvmlInit", "nvmlShutdown", "nvmlDeviceGetHandleByIndex"):
        setattr(nvml, name, boom)

    sys.modules["pynvml"] = nvml
    try:
        with pytest.raises(DeviceProbeError):
            NvmlDeviceProbe().probe()
    finally:
        del sys.modules["pynvml"]


def test_a_static_probe_returns_exactly_what_it_was_given() -> None:
    """Fabrication is still possible — but only when someone constructs it deliberately."""
    report = DeviceReport(
        compute_capability="sm_121",
        architecture="arm64",
        driver_version="test",
        cuda_version="test",
        allocatable_bytes=Bytes(112_000_000_000),
        bandwidth_bytes_per_second=Bytes(0),
        unified_memory_coherent=True,
    )
    assert StaticDeviceProbe(report).probe() is report


def test_the_host_architecture_is_read_not_assumed() -> None:
    """It was hardcoded to ``aarch64``, which is a lie on the machine this runs on.

    The manifest's ``runtime.arch`` gate is checked against this value, so a wrong answer
    either loads a model built for another architecture or refuses one that would have run.
    """
    assert host_architecture() in {"arm64", "amd64"}
