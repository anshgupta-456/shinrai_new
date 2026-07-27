"""Environments, and the invariants each one must satisfy.

Per-environment differences are *asserted*, not merely defaulted. A default can be
overridden by a TOML file or an environment variable; an assertion cannot. That
difference is what makes the privacy controls a property of production rather than a
suggestion in a config file — a production process with swap enabled refuses to boot.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import TYPE_CHECKING

from spark.common.errors import ConfigurationError

if TYPE_CHECKING:
    from spark.config.settings import Settings


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"


type Invariant = tuple[str, Callable[["Settings"], bool]]
"""A stable code and a predicate that must hold. The code is what gets logged."""

_UNIVERSAL_INVARIANTS: Sequence[Invariant] = (
    # Applied in every environment. An admission decision that leaves no record cannot
    # be reviewed after an incident, and the habit of running without the record
    # locally is how a deployment ends up without it.
    ("all.observability.decision_log", lambda s: s.observability.decision_log_enabled),
)

_PRODUCTION_INVARIANTS: Sequence[Invariant] = (
    # Identity. An unauthenticated compute plane is a shared one.
    ("production.identity.mtls_required", lambda s: s.security.identity_mode.is_mutual_tls),
    ("production.admin.auth_required", lambda s: s.security.admin_requires_auth),
    # Zero-persistence controls. Each of these can write another tenant's KV cache to
    # disk, which is the one thing this server promises never to do.
    ("production.privacy.readonly_rootfs", lambda s: s.privacy.require_readonly_rootfs),
    ("production.privacy.swap_disabled", lambda s: s.privacy.require_swap_disabled),
    ("production.privacy.hibernation_masked", lambda s: s.privacy.require_hibernation_masked),
    ("production.privacy.coredumps_disabled", lambda s: s.privacy.require_coredumps_disabled),
    # Memory. Weights and activation are the two regions that grow, and an unbounded
    # ceiling on either means the KV pool can be handed out to the last byte and then
    # have nowhere to give it back from — the engine pre-allocates its pool at startup
    # and unload does not return memory (feasibility review B8). Declared here rather
    # than defaulted because the right number is a property of the hardware and the
    # residency plan, and a default would be a guess at both.
    ("production.memory.weights_pool_declared", lambda s: s.memory.weights_pool_bytes is not None),
    (
        "production.memory.activation_pool_declared",
        lambda s: s.memory.activation_pool_bytes is not None,
    ),
    # Trust. An unsigned artifact decides how much memory the runtime will hand a
    # process it did not build.
    ("production.models.signatures_required", lambda s: s.models.require_signatures),
    # Observability.
    ("production.observability.structured_logs", lambda s: s.observability.log_format.is_json),
    ("production.observability.metrics_enabled", lambda s: s.observability.metrics_enabled),
)

_TESTING_INVARIANTS: Sequence[Invariant] = (
    # A test run that reaches a real identity provider is not hermetic.
    ("testing.identity.must_be_fake", lambda s: s.security.identity_mode.is_fake),
)

_DEVELOPMENT_INVARIANTS: Sequence[Invariant] = ()
"""Empty by design. Developer laptops swap and hibernate, and asserting otherwise would
make the runtime unrunnable locally. The controls that still apply are the universal
ones."""

_INVARIANTS: dict[Environment, Sequence[Invariant]] = {
    Environment.PRODUCTION: _PRODUCTION_INVARIANTS,
    Environment.TESTING: _TESTING_INVARIANTS,
    Environment.DEVELOPMENT: _DEVELOPMENT_INVARIANTS,
}


def assert_profile_invariants(settings: Settings) -> None:
    """Raise ``ConfigurationError`` naming every violated invariant.

    All violations are reported at once rather than one per restart: a boot loop that
    reveals one misconfiguration at a time turns a five-minute fix into an afternoon.
    """
    checks = (*_UNIVERSAL_INVARIANTS, *_INVARIANTS[settings.environment])
    violations = [code for code, holds in checks if not holds(settings)]
    if violations:
        raise ConfigurationError(
            f"{settings.environment.value} profile invariants violated: {', '.join(violations)}"
        )
