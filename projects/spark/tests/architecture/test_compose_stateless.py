"""The zero-persistence controls, asserted over the compose files.

``spark-stateless-compute.md`` §7 requires the compute plane to hold nothing across a
restart. Most of that is enforced in code; the part that is not is the container's own
shape, which lives in a YAML file no type checker reads. This test is that file's
type checker.

**The distinction this test exists to draw is between a named volume and a read-only
bind.** An earlier version forbade the ``volumes`` key outright, which sounds stricter
and is in fact unusable: the design (Phase 1 §10) requires exactly two mounts — the
configuration directory and the model registry — and both are read-only. Forbidding
them does not remove state from the container, it removes the configuration and makes
the container unable to boot at all, which is what happened. So the rule is stated the
way it was always meant: **no named volumes, no writable mount, and tmpfs is the only
path anything may write to.** That is strictly stronger than a blanket ban, because a
blanket ban says nothing about the `:ro` flag on the mounts a future author will add
anyway.

The second half of the file checks something a static reading cannot: that the
environment each compose file declares actually *resolves to valid settings*. A compose
file whose ``queue_depth`` names a workload class that does not exist is not a
deployment, and the only way to find that out was to run it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from spark.config.loader import load_settings
from spark.config.profiles import Environment

PROJECT_ROOT = Path(__file__).parent.parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"

PRODUCTION_COMPOSE = PROJECT_ROOT / "docker-compose.yml"
DEV_OVERLAY = PROJECT_ROOT / "docker-compose.dev.yml"

TMPFS_ROOT = "/tmp"
"""The one writable path. A string to compare against, not a path this test opens."""


def _load(path: Path) -> dict[str, Any]:
    assert path.is_file(), f"{path.name} must exist"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict), f"{path.name} must be a mapping"
    return document


def _services(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    services = document.get("services")
    assert isinstance(services, dict) and services, "compose must declare services"
    return services


def _environment(service: dict[str, Any]) -> dict[str, str]:
    """Read either compose environment form.

    Compose accepts a mapping and a ``KEY=VALUE`` list, and a test that understands only
    one of them fails for a reason that has nothing to do with the control it checks.
    """
    declared = service.get("environment", {})
    if isinstance(declared, dict):
        return {str(key): str(value) for key, value in declared.items()}
    pairs = (str(entry).partition("=") for entry in declared)
    return {key: value for key, _, value in pairs}


# --------------------------------------------------------------------------------------
# Container shape
# --------------------------------------------------------------------------------------


def _tmpfs_backed_volumes(document: dict[str, Any]) -> set[str]:
    """Named volumes proven to be RAM-backed, by their own declaration.

    Returned as a set so the mount check can ask *"is this volume tmpfs?"* rather than
    *"is this volume called uds_socket?"*. The earlier version special-cased the name, which
    meant anything sharing that name inherited the exemption and any tmpfs volume with a
    different name did not.
    """
    backed: set[str] = set()
    for name, config in (document.get("volumes") or {}).items():
        options = (config or {}).get("driver_opts") or {}
        if options.get("type") == "tmpfs":
            backed.add(str(name))
    return backed


def test_every_named_volume_is_tmpfs_backed() -> None:
    """A named volume is durable storage — unless it is explicitly RAM-backed.

    The two containers need a shared path for the UDS, and a host bind would be a writable
    path outside tmpfs that the zero-persistence auditor counts. A tmpfs-backed named volume
    is the one form of shared writable space that still forgets everything, so it is
    permitted — and required to prove it.
    """
    document = _load(PRODUCTION_COMPOSE)
    for name, config in (document.get("volumes") or {}).items():
        options = (config or {}).get("driver_opts") or {}
        assert options.get("type") == "tmpfs", (
            f"volume {name!r} is not tmpfs-backed: a named volume is durable storage "
            f"attached to a plane that promises to forget everything"
        )
        flags = str(options.get("o", ""))
        for flag in ("noexec", "nosuid", "nodev"):
            assert flag in flags, f"volume {name!r} must set {flag}; it is a writable path"


def test_every_service_is_read_only_with_tmpfs_scratch() -> None:
    for name, service in _services(_load(PRODUCTION_COMPOSE)).items():
        assert service.get("read_only") is True, f"{name} must set read_only: true"

        tmpfs = service.get("tmpfs")
        assert tmpfs, f"{name} must declare a tmpfs scratch: a read-only rootfs with no /tmp"
        mounts = [str(entry).split(":", 1)[0] for entry in tmpfs]
        assert TMPFS_ROOT in mounts, f"{name} must mount {TMPFS_ROOT} as tmpfs"

        # noexec/nosuid/nodev on the one writable path. Without them the scratch is a
        # place to stage and run something, which is a different container than the one
        # this file describes.
        options = ",".join(str(entry) for entry in tmpfs)
        for flag in ("noexec", "nosuid", "nodev"):
            assert flag in options, f"{name} tmpfs must set {flag}"


def test_every_mount_is_a_read_only_bind() -> None:
    """Binds are permitted; writable ones are not.

    This is the rule the design states (Phase 1 §10) and the one the previous version of
    this test could not express. A mount is legal when it is a bind — a host path, not a
    named-volume identifier — and carries ``:ro``.

    One exception, and it is checked by *property* rather than by name: a named volume that
    the document declares tmpfs-backed may be writable, because RAM-backed shared space is
    how two containers reach one socket without a writable host path. Checking the name
    instead — as an earlier version did — exempts anything that happens to be called the same
    thing and refuses any other volume that is genuinely tmpfs.
    """
    document = _load(PRODUCTION_COMPOSE)
    tmpfs_volumes = _tmpfs_backed_volumes(document)
    for name, service in _services(document).items():
        for mount in service.get("volumes", []):
            assert isinstance(mount, str), (
                f"{name}: long-form mounts are not used here; the short form keeps the "
                f"read-only flag visible in one place"
            )
            parts = mount.split(":")
            source, _, options = parts[0], parts[1], parts[2:]

            if source in tmpfs_volumes:
                # RAM-backed and proven so by test_every_named_volume_is_tmpfs_backed.
                continue

            assert source.startswith((".", "/", "$", "~")), (
                f"{name}: {source!r} is a named volume, not a bind. Named volumes are "
                f"durable storage"
            )
            assert "ro" in options, (
                f"{name}: {mount!r} is writable. Every mount into a stateless plane is "
                f"read-only; the only writable path is the tmpfs scratch"
            )


def test_privilege_and_coredump_controls() -> None:
    for name, service in _services(_load(PRODUCTION_COMPOSE)).items():
        assert service.get("security_opt") == ["no-new-privileges:true"], (
            f"{name} must set no-new-privileges"
        )
        assert service.get("cap_drop") == ["ALL"], f"{name} must drop all capabilities"
        # B9: a core dump of the engine process is the KV pool written to disk.
        assert service.get("ulimits", {}).get("core") == 0, f"{name} must disable core dumps"


def test_published_ports_stay_on_loopback() -> None:
    """The compute plane is reached by desktops through a fronting proxy, never directly.

    Until mTLS lands (Q4), a port published on ``0.0.0.0`` is an unauthenticated GPU.
    """
    for name, service in _services(_load(PRODUCTION_COMPOSE)).items():
        for published in service.get("ports", []):
            assert str(published).startswith("127.0.0.1:"), (
                f"{name}: {published!r} must bind loopback on the host"
            )


def test_dev_overlay_does_not_weaken_the_controls() -> None:
    """An overlay may relax configuration. It may not relax containment.

    Overlays are the natural place for "just for local work" to appear, and the controls
    above are the ones whose absence is invisible until an incident.
    """
    for name, service in _services(_load(DEV_OVERLAY)).items():
        assert service.get("read_only") is not False, f"{name} overlay must not disable read_only"
        assert "volumes" not in service, (
            f"{name} overlay must not add mounts; the production file states the complete set"
        )
        assert service.get("privileged") is not True, f"{name} overlay must not grant privilege"


def test_auditor_sidecar_is_observational_peer() -> None:
    """S3-M11: spark-auditor exposes the existing auditor; it does not manage Spark."""
    services = _services(_load(PRODUCTION_COMPOSE))
    assert "spark-auditor" in services, "S3-M11 requires the spark-auditor compose service"
    auditor = services["spark-auditor"]

    assert auditor.get("depends_on") in (None, {}, []), (
        "spark-auditor must not supervise Spark via depends_on"
    )
    entry = auditor.get("entrypoint") or auditor.get("command")
    assert entry is not None
    rendered = " ".join(str(part) for part in entry)
    assert "spark.hostguard.sidecar" in rendered

    # Host visibility: only the three LinuxHost pseudo-files, each :ro.
    required = {
        "/proc/meminfo:/host/proc/meminfo:ro",
        "/proc/mounts:/host/proc/mounts:ro",
        "/sys/power/state:/host/sys/power/state:ro",
    }
    mounts = set(auditor.get("volumes") or [])
    assert required <= mounts, f"missing host-visibility mounts: {required - mounts}"
    for mount in mounts:
        assert mount.endswith(":ro") or mount.split(":")[0] in _tmpfs_backed_volumes(
            _load(PRODUCTION_COMPOSE)
        ), f"auditor mount must be read-only: {mount}"

    assert "127.0.0.1:8903:8903" in [str(p) for p in auditor.get("ports", [])]


# --------------------------------------------------------------------------------------
# The environment each file declares must resolve to valid settings
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("compose", "expected"),
    [
        (PRODUCTION_COMPOSE, Environment.PRODUCTION),
        (DEV_OVERLAY, Environment.DEVELOPMENT),
    ],
)
def test_declared_environment_resolves_to_valid_settings(
    compose: Path, expected: Environment, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Boot the configuration the compose file asks for, without booting a container.

    This is the check that was missing. ``docker-compose.yml`` previously named two
    workload classes that do not exist and an identity mode its own profile forbids;
    both are boot failures, and neither was reachable from any test because the suite
    only ever read the file as text. Resolving the declared environment through the real
    loader catches that class of defect in CI, on any machine, with no Docker daemon.

    It cannot catch everything a container would — a missing mount, a bad base image —
    which is why a container boot belongs in the Phase 2 entry gate. It catches the part
    that is pure configuration, which is where the defects were.
    """
    for name in [key for key in __import__("os").environ if key.startswith("SPARK_")]:
        monkeypatch.delenv(name, raising=False)

    services = _services(_load(compose))
    # The API service owns Spark settings. The auditor sidecar is observational and does
    # not load spark.config (import boundary); skip it when selecting the env under test.
    api = services.get("spark-api") or next(iter(services.values()))
    environment = _environment(api)
    assert environment, f"{compose.name} must declare the environment it runs under"

    for key, value in environment.items():
        monkeypatch.setenv(key, value)

    settings = load_settings(config_dir=CONFIG_DIR)
    assert settings.environment is expected
