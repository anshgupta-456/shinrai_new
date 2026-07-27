"""Reading the host, behind a Protocol, with "unknown" as a first-class answer.

Every reader returns ``None`` when it cannot determine the truth, and the audit treats
``None`` as a violation. That is the important design decision in this file. The
alternative — assuming the control is in place when the file is missing or unreadable —
means a container that cannot see ``/sys/power`` reports itself compliant, which is
precisely the deployment where the claim is least likely to hold. An operator who
genuinely cannot expose that information turns the specific requirement off, which is a
visible, reviewable decision rather than a silent one.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from types import ModuleType
from typing import Final, Protocol

from spark.common.units import Bytes
from spark.hostguard.filesystem import MountTable, parse_mounts

PROC_MEMINFO: Final = Path("/proc/meminfo")
PROC_MOUNTS: Final = Path("/proc/mounts")
SYS_POWER_STATE: Final = Path("/sys/power/state")

_SWAP_TOTAL: Final = re.compile(r"^SwapTotal:\s+(\d+)\s+kB", re.MULTILINE)

_RESOURCE: ModuleType | None
try:
    # Not importable on Windows, where developers run the test suite. Imported by name
    # so that the platform difference is handled once, here, instead of by a
    # platform check at every call site.
    _RESOURCE = importlib.import_module("resource")
except ImportError:  # pragma: no cover — exercised only on Windows
    _RESOURCE = None


class HostInspector(Protocol):
    """What the audit needs to know about the machine. ``None`` means "could not tell"."""

    def swap_total_bytes(self) -> Bytes | None: ...

    def hibernation_states(self) -> frozenset[str] | None:
        """The kernel's supported sleep states. ``disk`` present means hibernation works."""

    def core_limit_bytes(self) -> int | None:
        """``RLIMIT_CORE``: 0 disabled, -1 unlimited, a positive number a real cap."""

    def mount_table(self) -> MountTable | None: ...


class LinuxHost:
    """The production reader. Files are injectable so the tests need no real host."""

    def __init__(
        self,
        *,
        meminfo: Path = PROC_MEMINFO,
        mounts: Path = PROC_MOUNTS,
        power_state: Path = SYS_POWER_STATE,
    ) -> None:
        self._meminfo = meminfo
        self._mounts = mounts
        self._power_state = power_state

    def swap_total_bytes(self) -> Bytes | None:
        text = _read(self._meminfo)
        if text is None:
            return None
        match = _SWAP_TOTAL.search(text)
        if match is None:
            return None
        return Bytes(int(match.group(1)) * 1024)

    def hibernation_states(self) -> frozenset[str] | None:
        text = _read(self._power_state)
        if text is None:
            # Absent on a kernel built without suspend support, and unreadable in some
            # containers. Both are "unknown", and the audit fails closed on unknown.
            return None
        return frozenset(text.split())

    def core_limit_bytes(self) -> int | None:
        if _RESOURCE is None:
            return None
        soft, _hard = _RESOURCE.getrlimit(_RESOURCE.RLIMIT_CORE)
        # The soft limit is what the kernel enforces for this process. A zero soft limit
        # with an unlimited hard limit is still no core dump, and raising it would
        # require our own code to ask.
        return -1 if soft == _RESOURCE.RLIM_INFINITY else int(soft)

    def mount_table(self) -> MountTable | None:
        text = _read(self._mounts)
        if text is None:
            return None
        return MountTable(parse_mounts(text))


def _read(path: Path) -> str | None:
    """Read a small pseudo-file, or ``None``.

    Every failure mode collapses to ``None`` on purpose: missing, permission denied and
    "sysfs returned EINVAL" are the same answer for the audit's purposes, and
    distinguishing them here would put an error string into a control path that must
    stay content-free.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
