"""The device probe: the only component permitted to query the GPU.

Concentrated here for the same reason ``hostguard`` concentrates host access — it makes the
checks reviewable in one place and mockable in every test that is not on hardware.

!!! danger "This module must never invent a device"
    An earlier version caught every exception and returned a hardcoded 128 GB DGX Spark
    "for local dev testing without GPU". That is the most dangerous thing this file can do,
    and it is named precisely so it is not reintroduced.

    The supervisor's handshake reconciliation refuses to boot when the measured device is
    smaller than ``total_device_bytes`` claims. A probe that fabricates a perfect report
    **defeats that gate on exactly the machines it exists to protect** — no GPU, wrong
    driver, failed init. The runtime then starts and admits work against memory that does
    not exist, and the first symptom is an out-of-memory kill under load.

    So a probe that cannot measure **raises**. A deployment that wants a report without a
    device injects :class:`StaticDeviceProbe`, and the fabrication is then a decision
    someone made at the composition root rather than a silent fallback nobody sees.
"""

from __future__ import annotations

import contextlib
import warnings
from dataclasses import dataclass
from typing import Any, ClassVar, Final, Protocol

from spark.common.errors import SparkError
from spark.common.units import Bytes
from spark.interfaces.engine import DeviceReport

COMPONENT: Final = "spark_engine.device"


class DeviceProbeError(SparkError):
    """The device could not be measured.

    Fatal by design. Every caller is deciding how much memory to hand out, and there is no
    safe answer to that question when the measurement failed.
    """

    code: ClassVar[str] = "engine.device_probe_failed"


class DeviceProbe(Protocol):
    """Measures the device. One method, because there is one question."""

    def probe(self) -> DeviceReport:
        """Return what the device actually is. Raises :class:`DeviceProbeError`."""


class NvmlDeviceProbe:
    """The real probe. Reads NVML and reports what it finds, or fails.

    ``pynvml`` is imported inside :meth:`probe` rather than at module scope so this module
    can be imported — and type-checked, and linted — on a machine with no NVML. Importing at
    the top made the whole module unloadable off-GPU, which is how it came to be dead code
    that nothing exercised.
    """

    def __init__(self, *, device_index: int = 0) -> None:
        self._index = device_index

    def probe(self) -> DeviceReport:
        nvml = _import_nvml()
        try:
            nvml.nvmlInit()
        except Exception as exc:
            raise DeviceProbeError(f"nvmlInit failed: {exc}") from exc
        try:
            return self._read(nvml)
        except DeviceProbeError:
            raise
        except Exception as exc:
            raise DeviceProbeError(f"NVML query failed: {exc}") from exc
        finally:
            # A failed shutdown cannot invalidate a read that already succeeded.
            with contextlib.suppress(Exception):
                nvml.nvmlShutdown()

    def _read(self, nvml: Any) -> DeviceReport:
        handle = nvml.nvmlDeviceGetHandleByIndex(self._index)
        info = nvml.nvmlDeviceGetMemoryInfo(handle)
        major, minor = nvml.nvmlDeviceGetCudaComputeCapability(handle)
        cuda_raw = int(nvml.nvmlSystemGetCudaDriverVersion())

        return DeviceReport(
            compute_capability=f"sm_{major}{minor}",
            # Read from the host, not assumed. A hardcoded "aarch64" is a lie on x86, and
            # the manifest's `runtime.arch` gate is checked against this value.
            architecture=host_architecture(),
            driver_version=_as_text(nvml.nvmlSystemGetDriverVersion()),
            cuda_version=f"{cuda_raw // 1000}.{(cuda_raw % 1000) // 10}",
            # `total`, not `free`: the budget is sized against the device, and the reserve
            # absorbs whatever else is transiently resident.
            allocatable_bytes=Bytes(int(info.total)),
            # Zero means "not measured". NVML does not report achieved bandwidth, and a
            # specification figure quoted as a measurement is worse than an honest zero:
            # every decode estimate scales linearly off this number. The P0 spike measures
            # it with a microbenchmark; until then it is not known.
            bandwidth_bytes_per_second=Bytes(0),
            unified_memory_coherent=_unified_memory_coherent(nvml, handle),
            # Live HBM occupancy for operator telemetry (SNAPSHOT path). Never fabricate:
            # these are NVML observations only.
            hbm_used_bytes=Bytes(int(info.used)),
            hbm_free_bytes=Bytes(int(info.free)),
        )


@dataclass(frozen=True, slots=True)
class StaticDeviceProbe:
    """A probe that returns a report it was handed. For CI, and nothing else.

    The honest counterpart to the fallback this module no longer has. The numbers are still
    fabricated, but a deployment must construct this class to get them, so "there is no GPU
    here" is visible at the composition root instead of hidden in an exception handler.
    """

    report: DeviceReport

    def probe(self) -> DeviceReport:
        return self.report


def host_architecture() -> str:
    """The host's architecture, normalised to the manifest's closed vocabulary.

    ``platform.machine()`` spells the same architecture several ways depending on the OS,
    and ``runtime.arch`` is a closed set, so an unnormalised value would fail the arch gate
    on a machine that can in fact run the model.
    """
    import platform  # noqa: PLC0415 — one call, on a cold path

    machine = platform.machine().lower()
    if machine in {"aarch64", "arm64"}:
        return "arm64"
    if machine in {"x86_64", "amd64"}:
        return "amd64"
    return machine


def _import_nvml() -> Any:
    """Obtain the NVML binding, or refuse.

    Catches **any** failure, not just ``ImportError``, and that breadth is the point. The
    contract this function owes its caller is "a usable NVML module, or ``DeviceProbeError``" —
    the reason it could not deliver one is not the caller's problem, and an unhandled exception
    on the boot path is the one outcome that must not happen.

    Two real failures motivated the broadening, both found on a live host rather than reasoned
    about:

    *The deprecated shim.* The standalone ``pynvml`` distribution now installs a redirector
    that emits ``FutureWarning`` on import, pointing at ``nvidia-ml-py``. Under this project's
    ``filterwarnings = ["error"]`` that warning is *raised*, and an ``ImportError``-only guard
    let it escape as an unhandled ``FutureWarning``.

    *A broken install.* A present module whose shared library is missing raises ``OSError``
    from the loader, which is equally not an ``ImportError``.

    The warning is suppressed for the duration of our own import because this project has
    already done what it asks: ``nvidia-ml-py`` is what the ``gpu`` extra declares. Suppressing
    advice we have taken is not the same as ignoring it.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            import pynvml  # noqa: PLC0415 — deliberately lazy; see the class docstring
    except Exception as exc:
        raise DeviceProbeError(
            f"no usable NVML binding ({type(exc).__name__}: {exc}). Install the engine's "
            "`gpu` extra, or inject StaticDeviceProbe if this host has no GPU."
        ) from exc
    return pynvml


def _as_text(value: Any) -> str:
    """NVML returns bytes on some versions and str on others."""
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def _unified_memory_coherent(nvml: Any, handle: Any) -> bool:
    """Whether host and device share one coherent pool.

    Reported rather than assumed: the elastic-pool reasoning in the memory design only holds
    when it is true, and on a discrete card it is false. An undeterminable answer is reported
    as ``False`` — the conservative direction, because the alternative claims a property the
    budget depends on without evidence.
    """
    try:
        bar1 = nvml.nvmlDeviceGetBAR1MemoryInfo(handle)
        total = nvml.nvmlDeviceGetMemoryInfo(handle)
        # On unified memory the BAR1 aperture covers the whole pool. On a discrete card the
        # aperture is a fraction of it, which is exactly the split this flag denies.
        return int(bar1.bar1Total) >= int(total.total)
    except Exception:
        return False
