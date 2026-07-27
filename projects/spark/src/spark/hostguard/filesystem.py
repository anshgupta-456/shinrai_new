"""Mount parsing, and the distinction the audit turns on: does a write survive a reboot.

``/proc/mounts`` is the source of truth rather than ``os.statvfs`` or ``os.access``,
because the question is not "can this process write here" but "is there a disk-backed
filesystem mounted writable anywhere in this namespace". The second question is the one
that catches the mistake nobody notices in review — a read-only rootfs with a writable
volume mounted at ``/data``, which satisfies the letter of the control and defeats it
entirely.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

EPHEMERAL_FSTYPES: Final = frozenset(
    {
        # RAM-backed. Contents cannot survive a power cycle, which is the property the
        # audit actually cares about.
        "tmpfs",
        "ramfs",
        "devtmpfs",
        # Kernel pseudo-filesystems. Writable by design, and a write to one is a
        # syscall, not storage.
        "proc",
        "sysfs",
        "cgroup",
        "cgroup2",
        "devpts",
        "mqueue",
        "securityfs",
        "debugfs",
        "tracefs",
        "bpf",
        "pstore",
        "configfs",
        "fusectl",
        "nsfs",
        "binfmt_misc",
        "autofs",
        "hugetlbfs",
        "efivarfs",
    }
)
"""Everything else — ext4, xfs, btrfs, overlay, nfs, 9p, virtiofs — is disk or network
backed and therefore persistent. The list is an allow-list for the same reason
redaction's is: a new filesystem type should be reviewed, not silently trusted."""

_OCTAL_DIGITS: Final = 3
_MIN_MOUNT_FIELDS: Final = 4

VOLATILE_FSTYPES: Final = frozenset({"tmpfs", "ramfs"})
"""What a scratch path must be on. ``devtmpfs`` is RAM-backed but is not scratch space."""


@dataclass(frozen=True, slots=True)
class MountEntry:
    device: str
    mount_point: PurePosixPath
    fstype: str
    options: frozenset[str]

    @property
    def read_only(self) -> bool:
        return "ro" in self.options

    @property
    def persistent(self) -> bool:
        """Disk- or network-backed, so a write to it outlives the process."""
        return self.fstype not in EPHEMERAL_FSTYPES

    @property
    def volatile_scratch(self) -> bool:
        return self.fstype in VOLATILE_FSTYPES


def unescape(field: str) -> str:
    r"""``/proc/mounts`` octal-escapes space, tab, newline and backslash as ``\040`` etc.

    Handled rather than ignored because a mount point containing a space would
    otherwise parse as two fields and shift every later column, which would silently
    misclassify the filesystem type — the one field the audit depends on.
    """
    if "\\" not in field:
        return field
    out: list[str] = []
    index = 0
    while index < len(field):
        char = field[index]
        if char == "\\":
            digits = field[index + 1 : index + 1 + _OCTAL_DIGITS]
            if len(digits) == _OCTAL_DIGITS and all(d in "01234567" for d in digits):
                out.append(chr(int(digits, 8)))
                index += 4
                continue
        out.append(char)
        index += 1
    return "".join(out)


def parse_mounts(text: str) -> tuple[MountEntry, ...]:
    """Parse ``/proc/mounts``. Malformed lines are skipped, never guessed at."""
    entries: list[MountEntry] = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < _MIN_MOUNT_FIELDS:
            continue
        device, point, fstype, options = fields[0], fields[1], fields[2], fields[3]
        entries.append(
            MountEntry(
                device=unescape(device),
                mount_point=PurePosixPath(unescape(point)),
                fstype=fstype,
                options=frozenset(options.split(",")),
            )
        )
    return tuple(entries)


class MountTable:
    """Answers "which filesystem governs this path" by longest-prefix match.

    Longest prefix, not first match: ``/`` governs every path, so a table searched in
    order would report the rootfs for a path that is actually on a tmpfs mounted at
    ``/tmp``, and the audit would reach the opposite conclusion from the truth.
    """

    def __init__(self, entries: tuple[MountEntry, ...]) -> None:
        self._entries = entries

    @property
    def entries(self) -> tuple[MountEntry, ...]:
        return self._entries

    def governing(self, path: Path | PurePosixPath) -> MountEntry | None:
        target = PurePosixPath(path)
        best: MountEntry | None = None
        for entry in self._entries:
            governs = target == entry.mount_point or _is_relative_to(target, entry.mount_point)
            deeper = best is None or len(entry.mount_point.parts) >= len(best.mount_point.parts)
            if governs and deeper:
                best = entry
        return best

    def root(self) -> MountEntry | None:
        return next((e for e in self._entries if e.mount_point == PurePosixPath("/")), None)

    def writable_persistent(self, allowed: tuple[Path, ...] = ()) -> tuple[MountEntry, ...]:
        """Every writable, disk-backed mount that is not explicitly permitted.

        The rootfs is included when writable; it is reported under its own code by the
        audit, so callers filter it out rather than this method hiding it.
        """
        permitted = tuple(PurePosixPath(path) for path in allowed)
        return tuple(
            entry
            for entry in self._entries
            if entry.persistent
            and not entry.read_only
            and not any(_is_relative_to(entry.mount_point, p) for p in permitted)
        )


def _is_relative_to(path: PurePosixPath, parent: PurePosixPath) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True
