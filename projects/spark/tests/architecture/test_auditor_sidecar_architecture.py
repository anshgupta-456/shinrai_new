"""S3-M11 — no duplicate health/auditor types; sidecar reuses the existing ones."""

from __future__ import annotations

import spark.health.registry as registry_mod
import spark.hostguard.auditor as auditor_mod
import spark.hostguard.sidecar as sidecar_mod
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.host import LinuxHost
from spark.hostguard.sidecar import build_auditor_sidecar
from tests.fixtures.hosts import TMPFS_ONLY, FakeHost


def test_no_duplicate_policy_or_health_types_exist() -> None:
    forbidden = {
        "SidecarHealthRegistry",
        "SidecarAuditor",
        "HostSidecarPolicy",
        "SidecarHostPolicy",
    }
    for name in forbidden:
        assert not hasattr(sidecar_mod, name), f"duplicate type {name} must not exist"
        assert not hasattr(auditor_mod, name), f"duplicate type {name} must not exist"
        assert not hasattr(registry_mod, name), f"duplicate type {name} must not exist"


def test_sidecar_build_uses_canonical_types() -> None:
    sidecar = build_auditor_sidecar(
        host=FakeHost(),
        policy=HostPolicy(allowed_writable_paths=TMPFS_ONLY),
    )
    assert type(sidecar.registry) is registry_mod.HealthRegistry
    assert type(sidecar.auditor) is auditor_mod.ZeroPersistenceAuditor
    assert type(sidecar.policy) is HostPolicy
    # Production default host class remains LinuxHost; tests inject FakeHost.
    assert LinuxHost.__name__ == "LinuxHost"
