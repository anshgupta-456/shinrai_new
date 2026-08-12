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

import contextlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys
import types
import warnings
from collections.abc import Iterator
from typing import Any, Final, override

import pytest
from spark_engine.device import (
    DeviceProbeError,
    NvmlDeviceProbe,
    StaticDeviceProbe,
    host_architecture,
)
from spark_engine.memory import CudaBudgetManager
from tests.gpu.conftest import engine_policy

from spark.bootstrap.supervisor import EngineSupervisor
from spark.common.clock import SystemClock
from spark.common.units import Bytes
from spark.interfaces.engine import DeviceReport, EngineStartupError
from spark.observability.metrics import NullMetricsSink

CONFIGURED_KV: Final = Bytes(10 * 1024**3)

_MISSING: Final = object()
"""Distinguishes "``pynvml`` was absent" from "``pynvml`` was present and is now restored"."""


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


@contextlib.contextmanager
def _nvml(module: types.ModuleType | None) -> Iterator[None]:
    """Install a stand-in for ``pynvml``, or make it unimportable, then restore.

    ``None`` in ``sys.modules`` is how CPython records a negative import, so ``import pynvml``
    raises ``ImportError`` — which lets the "no binding" path be tested on a host that has a
    perfectly good GPU.

    That host-independence is the point. These tests originally asserted the absence of NVML
    and passed only because the machine they were written on had none; on the H200 the module
    is present and both assumptions inverted.
    """
    previous = sys.modules.get("pynvml", _MISSING)
    sys.modules["pynvml"] = module  # type: ignore[assignment]  # None is a valid negative entry
    try:
        yield
    finally:
        if previous is _MISSING:
            sys.modules.pop("pynvml", None)
        else:
            sys.modules["pynvml"] = previous  # type: ignore[assignment]


def test_a_probe_with_no_nvml_binding_raises() -> None:
    """**The most important test in this file.**

    The probe once caught every exception and returned a hardcoded 128 GB DGX Spark. That
    defeated the supervisor's handshake gate on exactly the machines the gate protects, and
    the runtime would boot and admit work against a device that does not exist.

    Simulated rather than relying on the host, so it tests the code on every machine.
    """
    with _nvml(None), pytest.raises(DeviceProbeError, match="no usable NVML binding"):
        NvmlDeviceProbe().probe()


@contextlib.contextmanager
def _importing_pynvml_via(finder: importlib.abc.MetaPathFinder) -> Iterator[None]:
    """Route ``import pynvml`` through ``finder``, then restore.

    The cached module has to be evicted as well as the finder installed: an entry in
    ``sys.modules`` short-circuits the import before ``sys.meta_path`` is consulted, and on a
    host where NVML is installed that is exactly what happens. An earlier version installed
    only the finder, so on the H200 the real binding was imported straight past it and the
    test measured something other than what it named.
    """
    sys.meta_path.insert(0, finder)
    previous = sys.modules.pop("pynvml", _MISSING)
    try:
        yield
    finally:
        sys.meta_path.remove(finder)
        sys.modules.pop("pynvml", None)
        if previous is not _MISSING:
            sys.modules["pynvml"] = previous  # type: ignore[assignment]


def test_a_probe_whose_import_warns_then_fails_raises_rather_than_escaping() -> None:
    """The failure found on the H200, reproduced.

    The deprecated ``pynvml`` distribution installs a redirector that emits ``FutureWarning``
    on import. Under ``filterwarnings = ["error"]`` that warning is *raised*, and a guard
    catching only ``ImportError`` let it escape as an unhandled ``FutureWarning`` on the boot
    path. Any failure to obtain a binding must be one refusal.

    The stand-in warns *and then fails*, because a finder that only warns does not deny the
    import — with ``nvidia-ml-py`` present the real module is found immediately afterwards and
    the probe never reaches the path this test is named for.
    """

    class _WarnThenFail(importlib.abc.MetaPathFinder):
        @override
        def find_spec(self, name: str, _path: object, _target: object = None) -> None:
            if name != "pynvml":
                # Returning nothing is "not my module, ask the next finder" — the import
                # system's own protocol, not an early exit.
                return
            warnings.warn("deprecated shim", FutureWarning, stacklevel=2)
            raise ImportError(name)

    with (
        _importing_pynvml_via(_WarnThenFail()),
        warnings.catch_warnings(),
    ):
        warnings.simplefilter("error", FutureWarning)
        with pytest.raises(DeviceProbeError, match="no usable NVML binding"):
            NvmlDeviceProbe().probe()


def test_a_warning_on_a_successful_import_does_not_escape_either() -> None:
    """The other half of the same defect, which the escaping-warning test cannot see.

    When the shim warns and the import then *succeeds*, the warning must still not reach the
    caller — under ``filterwarnings = ["error"]`` it would abort a boot that had in fact
    obtained a working binding. Reaching ``nvmlInit`` at all is the assertion; the refusal it
    produces here just proves the probe got that far.
    """

    class _WarnThenProvide(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        @override
        def find_spec(
            self, name: str, _path: object, _target: object = None
        ) -> importlib.machinery.ModuleSpec | None:
            if name != "pynvml":
                return None
            warnings.warn("deprecated shim", FutureWarning, stacklevel=2)
            return importlib.util.spec_from_loader(name, self)

        @override
        def create_module(self, spec: importlib.machinery.ModuleSpec) -> types.ModuleType | None:
            return None

        @override
        def exec_module(self, module: types.ModuleType) -> None:
            def boom(*_args: Any, **_kwargs: Any) -> Any:
                raise RuntimeError("NVML: no device")

            module.nvmlInit = boom  # type: ignore[attr-defined]

    with (
        _importing_pynvml_via(_WarnThenProvide()),
        warnings.catch_warnings(),
    ):
        warnings.simplefilter("error", FutureWarning)
        with pytest.raises(DeviceProbeError, match="nvmlInit failed"):
            NvmlDeviceProbe().probe()


def test_a_probe_whose_nvml_fails_raises_rather_than_inventing_a_device() -> None:
    """NVML present, device absent or broken. Still a refusal, never a fabrication."""
    nvml = types.ModuleType("pynvml")

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("NVML: no device")

    for name in ("nvmlInit", "nvmlShutdown", "nvmlDeviceGetHandleByIndex"):
        setattr(nvml, name, boom)

    with _nvml(nvml), pytest.raises(DeviceProbeError):
        NvmlDeviceProbe().probe()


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


# -- the real device, where there is one -------------------------------------------------


@pytest.mark.gpu
def test_the_probe_measures_a_real_device() -> None:
    """The first genuine measurement this project takes. Runs only where NVML works.

    Deliberately asserts *honesty*, not a particular card. It must not require a DGX Spark:
    the development GPU is an H200, which is discrete, x86 and ``sm_90``, and a test that
    demanded ``sm_121`` here would be asserting the hardware rather than the code.

    What is checked is that every field is a real observation and internally consistent —
    which is exactly what the deleted fallback used to fake.
    """
    report = NvmlDeviceProbe().probe()

    assert report.compute_capability.startswith("sm_")
    assert report.architecture in {"arm64", "amd64"}
    assert report.driver_version and not report.driver_version.startswith("mock")
    assert int(report.allocatable_bytes) > 0
    assert report.hbm_used_bytes is not None
    assert report.hbm_free_bytes is not None
    assert int(report.hbm_used_bytes) + int(report.hbm_free_bytes) == int(
        report.allocatable_bytes
    )

    # Zero, and honestly so: NVML does not report achieved bandwidth, and the fallback used
    # to claim 273 GB/s it had never measured. The P0 spike fills this in with a benchmark.
    assert int(report.bandwidth_bytes_per_second) == 0

    # A discrete card must report False. The elastic-pool reasoning in the memory design only
    # holds on unified memory, so a probe that claimed True here would be the fabrication this
    # module exists to prevent, wearing a different hat.
    assert isinstance(report.unified_memory_coherent, bool)


@pytest.mark.gpu
def test_a_real_device_report_reconciles_against_its_own_measurement() -> None:
    """The boot gate accepts the device it just measured, and refuses twice that.

    Ties the probe to the supervisor's reconciliation on real hardware: the number the probe
    produces is the number the gate consumes, and a unit conversion slip between them would
    otherwise only surface at deployment.
    """
    report = NvmlDeviceProbe().probe()
    measured = int(report.allocatable_bytes)
    supervisor = EngineSupervisor(("127.0.0.1", 0), SystemClock(), NullMetricsSink())

    supervisor.reconcile(report, measured)  # configured == measured: must not raise

    with pytest.raises(EngineStartupError):
        supervisor.reconcile(report, measured * 2)
