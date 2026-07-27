"""Hosts that are compliant, non-compliant, and unreadable.

The unreadable one is the important fixture. It is the deployment the audit is most
likely to meet — a container that cannot see ``/sys/power`` — and the case where a
naive implementation reports success.
"""

from __future__ import annotations

from pathlib import Path

from spark.common.units import Bytes
from spark.hostguard.filesystem import MountTable, parse_mounts

COMPLIANT_MOUNTS = """\
overlay / overlay ro,relatime,lowerdir=/a,upperdir=/b 0 0
proc /proc proc rw,nosuid,nodev,noexec,relatime 0 0
sysfs /sys sysfs ro,nosuid,nodev,noexec,relatime 0 0
tmpfs /tmp tmpfs rw,nosuid,nodev,noexec,relatime,size=2097152k 0 0
tmpfs /dev/shm tmpfs rw,nosuid,nodev 0 0
/dev/nvme0n1p1 /models ext4 ro,relatime 0 0
"""
"""What the production compose file produces: read-only root, one tmpfs scratch, the
model registry mounted read-only."""

LEAKY_MOUNTS = """\
overlay / overlay rw,relatime 0 0
/dev/nvme0n1p2 /data ext4 rw,relatime 0 0
tmpfs /tmp tmpfs rw,nosuid,nodev 0 0
"""
"""Writable root and a writable ext4 volume — the mistake that passes review."""

DISK_SCRATCH_MOUNTS = """\
overlay / overlay ro,relatime 0 0
/dev/nvme0n1p3 /tmp ext4 rw,relatime 0 0
"""
"""Read-only root, but scratch is on a disk. The letter of the control, not its intent."""


class FakeHost:
    """Every reading is a constructor argument, including ``None`` for unknown."""

    def __init__(
        self,
        *,
        swap_bytes: int | None = 0,
        power_states: frozenset[str] | None = frozenset({"freeze", "mem"}),
        core_limit: int | None = 0,
        mounts: str | None = COMPLIANT_MOUNTS,
    ) -> None:
        self._swap = swap_bytes
        self._states = power_states
        self._core = core_limit
        self._mounts = mounts
        self.reads = 0

    def swap_total_bytes(self) -> Bytes | None:
        return None if self._swap is None else Bytes(self._swap)

    def hibernation_states(self) -> frozenset[str] | None:
        return self._states

    def core_limit_bytes(self) -> int | None:
        return self._core

    def mount_table(self) -> MountTable | None:
        self.reads += 1
        return None if self._mounts is None else MountTable(parse_mounts(self._mounts))

    def set_mounts(self, mounts: str) -> None:
        """Simulate a mount appearing under a running process."""
        self._mounts = mounts


TMPFS_ONLY: tuple[Path, ...] = (Path("/tmp"),)
