"""Mount parsing and classification.

Both bugs this file exists to prevent are silent: a first-match lookup that reports the
rootfs for a path on tmpfs, and an unescaped mount point that shifts every later column
so the filesystem type is read out of the wrong field.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from spark.hostguard.filesystem import (
    EPHEMERAL_FSTYPES,
    VOLATILE_FSTYPES,
    MountTable,
    parse_mounts,
    unescape,
)
from tests.fixtures.hosts import COMPLIANT_MOUNTS, LEAKY_MOUNTS


def test_a_line_becomes_device_point_type_and_options() -> None:
    (entry,) = parse_mounts("tmpfs /tmp tmpfs rw,nosuid,size=2g 0 0")

    assert entry.device == "tmpfs"
    assert entry.mount_point == PurePosixPath("/tmp")
    assert entry.fstype == "tmpfs"
    assert entry.options == frozenset({"rw", "nosuid", "size=2g"})
    assert not entry.read_only


def test_a_read_only_mount_is_recognised() -> None:
    (entry,) = parse_mounts("overlay / overlay ro,relatime 0 0")

    assert entry.read_only


def test_an_escaped_mount_point_is_decoded() -> None:
    # Without this the point parses as two fields and `fstype` is read from the options
    # column, so a disk would be classified by whatever word happened to land there.
    (entry,) = parse_mounts(r"/dev/sdb1 /mnt/my\040disk ext4 rw 0 0")

    assert entry.mount_point == PurePosixPath("/mnt/my disk")
    assert entry.fstype == "ext4"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("plain", "plain"),
        (r"a\040b", "a b"),
        (r"a\011b", "a\tb"),
        (r"a\012b", "a\nb"),
        (r"a\134b", "a\\b"),
        (r"trailing\\", "trailing\\\\"),
        (r"\999", r"\999"),
    ],
)
def test_unescape_handles_octal_and_leaves_anything_else_alone(raw: str, expected: str) -> None:
    assert unescape(raw) == expected


def test_a_malformed_line_is_skipped_rather_than_guessed_at() -> None:
    entries = parse_mounts("garbage\ntmpfs /tmp tmpfs rw 0 0\nalso bad\n")

    assert len(entries) == 1
    assert entries[0].mount_point == PurePosixPath("/tmp")


def test_the_longest_matching_mount_governs_a_path() -> None:
    table = MountTable(parse_mounts(COMPLIANT_MOUNTS))

    governing = table.governing(Path("/tmp/scratch/job-1"))

    assert governing is not None
    assert governing.mount_point == PurePosixPath("/tmp")
    assert governing.fstype == "tmpfs"


def test_a_path_under_no_specific_mount_falls_back_to_the_root() -> None:
    table = MountTable(parse_mounts(COMPLIANT_MOUNTS))

    governing = table.governing(Path("/usr/lib/spark"))

    assert governing is not None
    assert governing.mount_point == PurePosixPath("/")


def test_governing_returns_none_when_there_is_no_root_entry() -> None:
    table = MountTable(parse_mounts("tmpfs /tmp tmpfs rw 0 0"))

    assert table.governing(Path("/usr")) is None
    assert table.root() is None


def test_pseudo_filesystems_are_not_persistent() -> None:
    table = MountTable(parse_mounts(COMPLIANT_MOUNTS))
    by_point = {entry.mount_point: entry for entry in table.entries}

    # /proc is mounted rw in every container; a write to it is a syscall, not storage.
    assert not by_point[PurePosixPath("/proc")].persistent
    assert not by_point[PurePosixPath("/tmp")].persistent
    assert by_point[PurePosixPath("/models")].persistent


def test_a_compliant_table_has_no_writable_persistent_mount() -> None:
    table = MountTable(parse_mounts(COMPLIANT_MOUNTS))

    assert table.writable_persistent(allowed=(Path("/tmp"),)) == ()


def test_a_writable_disk_volume_is_reported_even_under_a_read_only_root() -> None:
    table = MountTable(parse_mounts(LEAKY_MOUNTS))

    offenders = {entry.mount_point for entry in table.writable_persistent(allowed=(Path("/tmp"),))}

    assert offenders == {PurePosixPath("/"), PurePosixPath("/data")}


def test_an_allowed_path_exempts_its_subtree_only() -> None:
    table = MountTable(
        parse_mounts("/dev/sda1 /scratch/a ext4 rw 0 0\n/dev/sda2 /elsewhere ext4 rw 0 0")
    )

    offenders = {e.mount_point for e in table.writable_persistent(allowed=(Path("/scratch"),))}

    assert offenders == {PurePosixPath("/elsewhere")}


def test_volatile_scratch_is_narrower_than_ephemeral() -> None:
    # devtmpfs is RAM-backed, so writes cannot persist, but it is /dev — not a place
    # scratch space may live.
    assert "devtmpfs" in EPHEMERAL_FSTYPES
    assert "devtmpfs" not in VOLATILE_FSTYPES
    assert VOLATILE_FSTYPES < EPHEMERAL_FSTYPES
