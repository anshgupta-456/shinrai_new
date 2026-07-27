"""The audit itself: a pure function from (host reading, policy) to violations.

Pure on purpose. The audit does no I/O — the ``HostInspector`` did that — so every
branch, including every "unknown", is testable without a Linux host, a container, or
root. That matters because these are the checks nobody can exercise by hand on the
machine where the code is written.

The policy is a value type rather than the ``Settings`` object: ``hostguard`` must not
import ``config`` (a contract in CI), and more usefully, the audit then states its own
inputs instead of depending on the shape of the configuration tree.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Final, override

from spark.common.errors import HostInvariantError
from spark.hostguard.filesystem import MountEntry, MountTable
from spark.hostguard.host import HostInspector

SWAP_ENABLED: Final = "swap_enabled"
SWAP_UNKNOWN: Final = "swap_unknown"
HIBERNATION_AVAILABLE: Final = "hibernation_available"
HIBERNATION_UNKNOWN: Final = "hibernation_unknown"
COREDUMPS_ENABLED: Final = "coredumps_enabled"
COREDUMPS_UNKNOWN: Final = "coredumps_unknown"
MOUNTS_UNKNOWN: Final = "mounts_unknown"
ROOTFS_WRITABLE: Final = "rootfs_writable"
ROOTFS_UNKNOWN: Final = "rootfs_unknown"
SCRATCH_NOT_VOLATILE: Final = "scratch_not_volatile"
SCRATCH_UNKNOWN: Final = "scratch_unknown"
WRITABLE_PERSISTENT_MOUNT: Final = "writable_persistent_mount"

ALL_CODES: Final = (
    SWAP_ENABLED,
    SWAP_UNKNOWN,
    HIBERNATION_AVAILABLE,
    HIBERNATION_UNKNOWN,
    COREDUMPS_ENABLED,
    COREDUMPS_UNKNOWN,
    MOUNTS_UNKNOWN,
    ROOTFS_WRITABLE,
    ROOTFS_UNKNOWN,
    SCRATCH_NOT_VOLATILE,
    SCRATCH_UNKNOWN,
    WRITABLE_PERSISTENT_MOUNT,
)
"""Listed explicitly so the auditor can publish a zero for every code.

A gauge that only appears once a violation fires makes "no data" and "compliant"
indistinguishable on a dashboard, and an operator cannot alert on the difference."""

PERSISTENT_WRITE_CODES: Final = frozenset({ROOTFS_WRITABLE, WRITABLE_PERSISTENT_MOUNT})
"""The subset that means a disk is writable right now — the number worth alerting on."""

HIBERNATE_STATE: Final = "disk"
"""``/sys/power/state`` lists ``disk`` when hibernation is available. Hibernation writes
all of RAM — including every resident KV block — to the swap device."""


@dataclass(frozen=True, slots=True)
class HostPolicy:
    """Which controls are required. Mapped from ``PrivacySettings`` by ``bootstrap``."""

    require_swap_disabled: bool = True
    require_hibernation_masked: bool = True
    require_coredumps_disabled: bool = True
    require_readonly_rootfs: bool = True
    """Also gates the mount audit — a read-only rootfs with a writable ext4 volume at
    ``/data`` satisfies the letter of the control and defeats its purpose, so the two
    are one requirement rather than two."""

    allowed_writable_paths: tuple[Path, ...] = field(default=())
    """The complete set of paths the deployment intends to be writable. Each must be on
    a RAM-backed filesystem; anything else writable is a violation."""


@dataclass(frozen=True, slots=True)
class Violation:
    """A stable code, and the mount it concerns when that is meaningful.

    No free text. These end up in a log record and in a boot failure message, and a
    formatted string would eventually carry a path that came from somewhere unexpected.
    """

    code: str
    path: PurePosixPath | None = None
    fstype: str | None = None

    @override
    def __str__(self) -> str:
        where = f" at {self.path}" if self.path is not None else ""
        kind = f" ({self.fstype})" if self.fstype is not None else ""
        return f"{self.code}{where}{kind}"


def audit(host: HostInspector, policy: HostPolicy) -> tuple[Violation, ...]:
    """Every violation, not the first.

    A boot that reports one problem per restart turns a five-minute deployment fix into
    an afternoon of restarts.
    """
    violations: list[Violation] = []
    if policy.require_swap_disabled:
        violations.extend(_swap(host))
    if policy.require_hibernation_masked:
        violations.extend(_hibernation(host))
    if policy.require_coredumps_disabled:
        violations.extend(_coredumps(host))
    if policy.require_readonly_rootfs:
        violations.extend(_filesystems(host, policy))
    return tuple(violations)


def assert_host_invariants(host: HostInspector, policy: HostPolicy) -> None:
    """Raise ``HostInvariantError`` if any required control is absent or unverifiable.

    Called before the object graph is built and before any listener is opened, so a
    non-compliant host produces a process that never accepted a single request.
    """
    violations = audit(host, policy)
    if violations:
        raise HostInvariantError(
            "host invariants violated: " + ", ".join(str(v) for v in violations)
        )


def _swap(host: HostInspector) -> tuple[Violation, ...]:
    total = host.swap_total_bytes()
    if total is None:
        return (Violation(SWAP_UNKNOWN),)
    # Any swap at all: the kernel chooses what to page out, and it will happily choose
    # a page of somebody's conversation.
    return (Violation(SWAP_ENABLED),) if total > 0 else ()


def _hibernation(host: HostInspector) -> tuple[Violation, ...]:
    states = host.hibernation_states()
    if states is None:
        return (Violation(HIBERNATION_UNKNOWN),)
    return (Violation(HIBERNATION_AVAILABLE),) if HIBERNATE_STATE in states else ()


def _coredumps(host: HostInspector) -> tuple[Violation, ...]:
    limit = host.core_limit_bytes()
    if limit is None:
        return (Violation(COREDUMPS_UNKNOWN),)
    # A core dump of this process is a byte-for-byte copy of whatever it was holding.
    return (Violation(COREDUMPS_ENABLED),) if limit != 0 else ()


def _filesystems(host: HostInspector, policy: HostPolicy) -> tuple[Violation, ...]:
    table = host.mount_table()
    if table is None:
        return (Violation(MOUNTS_UNKNOWN),)

    violations: list[Violation] = []
    root = table.root()
    if root is None:
        violations.append(Violation(ROOTFS_UNKNOWN))
    elif not root.read_only:
        violations.append(Violation(ROOTFS_WRITABLE, root.mount_point, root.fstype))

    violations.extend(_scratch(table, policy))
    violations.extend(
        Violation(WRITABLE_PERSISTENT_MOUNT, entry.mount_point, entry.fstype)
        for entry in table.writable_persistent(policy.allowed_writable_paths)
        if entry is not root
    )
    return tuple(violations)


def _scratch(table: MountTable, policy: HostPolicy) -> tuple[Violation, ...]:
    """Each intended-writable path must be RAM-backed.

    Without this, ``allowed_writable_paths`` becomes a way to exempt a disk from the
    audit, which is the opposite of what it is for.
    """
    violations: list[Violation] = []
    for path in policy.allowed_writable_paths:
        entry: MountEntry | None = table.governing(path)
        if entry is None:
            violations.append(Violation(SCRATCH_UNKNOWN, PurePosixPath(path)))
        elif not entry.volatile_scratch:
            violations.append(Violation(SCRATCH_NOT_VOLATILE, PurePosixPath(path), entry.fstype))
    return tuple(violations)
