"""The audit, including every "cannot tell" branch.

These are the checks that cannot be exercised by hand on the machine where the code is
written, so the fake host is the only place their behaviour is ever observed.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from spark.common.errors import HostInvariantError
from spark.hostguard import assertions
from spark.hostguard.assertions import HostPolicy, Violation, assert_host_invariants, audit
from tests.fixtures.hosts import (
    COMPLIANT_MOUNTS,
    DISK_SCRATCH_MOUNTS,
    LEAKY_MOUNTS,
    TMPFS_ONLY,
    FakeHost,
)

STRICT = HostPolicy(allowed_writable_paths=TMPFS_ONLY)


def _codes(violations: tuple[Violation, ...]) -> set[str]:
    return {violation.code for violation in violations}


def test_a_compliant_host_produces_no_violations() -> None:
    assert audit(FakeHost(), STRICT) == ()


def test_swap_of_any_size_is_a_violation() -> None:
    # Not a threshold: the kernel picks what to page out, and it will pick a page of
    # somebody's conversation.
    assert _codes(audit(FakeHost(swap_bytes=1), STRICT)) == {assertions.SWAP_ENABLED}


def test_unreadable_swap_information_is_a_violation_not_an_assumption() -> None:
    assert _codes(audit(FakeHost(swap_bytes=None), STRICT)) == {assertions.SWAP_UNKNOWN}


def test_available_hibernation_is_a_violation() -> None:
    host = FakeHost(power_states=frozenset({"freeze", "mem", "disk"}))

    assert _codes(audit(host, STRICT)) == {assertions.HIBERNATION_AVAILABLE}


def test_unreadable_power_states_is_a_violation() -> None:
    # The common container case, and the one where assuming compliance would be wrong.
    assert _codes(audit(FakeHost(power_states=None), STRICT)) == {assertions.HIBERNATION_UNKNOWN}


@pytest.mark.parametrize("limit", [1, 4096, -1])
def test_any_core_limit_other_than_zero_is_a_violation(limit: int) -> None:
    assert _codes(audit(FakeHost(core_limit=limit), STRICT)) == {assertions.COREDUMPS_ENABLED}


def test_an_unavailable_rlimit_is_a_violation() -> None:
    assert _codes(audit(FakeHost(core_limit=None), STRICT)) == {assertions.COREDUMPS_UNKNOWN}


def test_a_writable_root_and_a_writable_volume_are_reported_separately() -> None:
    violations = audit(FakeHost(mounts=LEAKY_MOUNTS), STRICT)

    assert _codes(violations) == {
        assertions.ROOTFS_WRITABLE,
        assertions.WRITABLE_PERSISTENT_MOUNT,
    }
    offender = next(v for v in violations if v.code == assertions.WRITABLE_PERSISTENT_MOUNT)
    assert offender.path == PurePosixPath("/data")
    assert offender.fstype == "ext4"


def test_a_disk_backed_scratch_path_is_a_violation() -> None:
    # Otherwise allowed_writable_paths becomes a way to exempt a disk from the audit,
    # which is the opposite of what it is for.
    violations = audit(FakeHost(mounts=DISK_SCRATCH_MOUNTS), STRICT)

    assert assertions.SCRATCH_NOT_VOLATILE in _codes(violations)


def test_a_scratch_path_on_no_known_mount_is_a_violation() -> None:
    host = FakeHost(mounts="tmpfs /run tmpfs rw 0 0")

    violations = audit(host, HostPolicy(allowed_writable_paths=(Path("/tmp"),)))

    assert assertions.SCRATCH_UNKNOWN in _codes(violations)


def test_an_unreadable_mount_table_is_a_violation() -> None:
    assert _codes(audit(FakeHost(mounts=None), STRICT)) == {assertions.MOUNTS_UNKNOWN}


def test_a_table_without_a_root_entry_is_a_violation() -> None:
    host = FakeHost(mounts="tmpfs /tmp tmpfs rw 0 0")

    assert assertions.ROOTFS_UNKNOWN in _codes(audit(host, HostPolicy()))


def test_every_violation_is_reported_not_just_the_first() -> None:
    # A boot that reveals one problem per restart turns a five-minute fix into an
    # afternoon.
    host = FakeHost(
        swap_bytes=1, power_states=frozenset({"disk"}), core_limit=-1, mounts=LEAKY_MOUNTS
    )

    assert len(_codes(audit(host, STRICT))) == 4 + 1


def test_a_disabled_requirement_is_not_checked() -> None:
    host = FakeHost(
        swap_bytes=1, power_states=frozenset({"disk"}), core_limit=-1, mounts=LEAKY_MOUNTS
    )
    policy = HostPolicy(
        require_swap_disabled=False,
        require_hibernation_masked=False,
        require_coredumps_disabled=False,
        require_readonly_rootfs=False,
    )

    assert audit(host, policy) == ()


def test_the_mount_audit_is_gated_by_the_rootfs_requirement() -> None:
    # Stated as a test because grouping them is a judgement call: a read-only root with
    # a writable ext4 volume satisfies the letter of the control and defeats its intent,
    # so they are one requirement.
    host = FakeHost(mounts=LEAKY_MOUNTS)

    assert audit(host, HostPolicy(require_readonly_rootfs=False)) == ()


def test_assert_raises_naming_every_violated_code() -> None:
    host = FakeHost(swap_bytes=1, core_limit=8)

    with pytest.raises(HostInvariantError) as caught:
        assert_host_invariants(host, STRICT)

    message = str(caught.value)
    assert assertions.SWAP_ENABLED in message
    assert assertions.COREDUMPS_ENABLED in message


def test_assert_is_silent_on_a_compliant_host() -> None:
    assert_host_invariants(FakeHost(), STRICT)


def test_a_violation_renders_its_mount_and_type_without_free_text() -> None:
    rendered = str(Violation(assertions.WRITABLE_PERSISTENT_MOUNT, PurePosixPath("/data"), "ext4"))

    assert rendered == "writable_persistent_mount at /data (ext4)"


def test_every_code_is_listed_for_metric_publication() -> None:
    # The auditor publishes a zero for each; a code missing from ALL_CODES would make
    # "no data" and "compliant" indistinguishable on a dashboard.
    module_codes = {
        value
        for name, value in vars(assertions).items()
        if name.isupper() and isinstance(value, str) and name != "HIBERNATE_STATE"
    }

    assert set(assertions.ALL_CODES) == module_codes


def test_the_compliant_fixture_is_what_the_compose_file_produces() -> None:
    assert "ro" in COMPLIANT_MOUNTS.splitlines()[0]
    assert audit(FakeHost(mounts=COMPLIANT_MOUNTS), STRICT) == ()
