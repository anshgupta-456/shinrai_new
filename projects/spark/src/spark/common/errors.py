"""The error taxonomy: one class per failure mode, each with a stable code.

Two rules make this taxonomy worth having.

**Codes are stable and machine-readable.** ``gateway.middleware.errors`` is the only
module permitted to translate them into HTTP, and it does so exhaustively; adding a
member here without a mapping is a test failure, not a 500.

**Messages carry no user content.** A message may name a component, a limit, or a
code. It may never contain a prompt, a filename, a document, or an answer — an
exception is the most common way private text escapes into a log.
"""

from __future__ import annotations

from typing import ClassVar


class SparkError(Exception):
    """Base for every deliberate failure in the runtime.

    Subclasses set ``code``. Anything raised that is *not* a ``SparkError`` is by
    definition a bug rather than a handled condition, which is a useful distinction
    to be able to make at the gateway boundary.
    """

    code: ClassVar[str] = "spark.unknown"


# --- startup ---------------------------------------------------------------
# Startup failures are fatal by design: the process must not open a listener in a
# state it cannot serve safely. See the design's §8.1.


class StartupError(SparkError):
    code: ClassVar[str] = "spark.startup"


class ConfigurationError(StartupError):
    """A setting is missing, malformed, or forbidden in this environment."""

    code: ClassVar[str] = "spark.startup.configuration"


class HostInvariantError(StartupError):
    """A zero-persistence control is not in force on this host.

    Swap enabled, hibernation unmasked, coredumps permitted, or a writable path
    outside the allow-list. Any of these can write another tenant's KV cache to
    disk, so production refuses to boot.
    """

    code: ClassVar[str] = "spark.startup.host_invariant"


class WiringError(StartupError):
    """The object graph is inconsistent — a dependency is missing or duplicated."""

    code: ClassVar[str] = "spark.startup.wiring"


# --- lifecycle -------------------------------------------------------------


class ComponentError(SparkError):
    code: ClassVar[str] = "spark.component"


class ShutdownTimeoutError(ComponentError):
    """A component did not stop by its deadline.

    Reported rather than waited on: clean shutdown is an optimisation, never a
    correctness requirement.
    """

    code: ClassVar[str] = "spark.component.shutdown_timeout"


# --- request lifecycle -----------------------------------------------------


class EngineCrashError(SparkError):
    """The engine process died or restarted while serving the request."""

    code: ClassVar[str] = "spark.request.engine_crash"


class RequestCancelledError(SparkError):
    """The caller withdrew, or a parent scope was cancelled."""

    code: ClassVar[str] = "spark.request.cancelled"


class DeadlineExceededError(SparkError):
    """The request's deadline passed before it could be served."""

    code: ClassVar[str] = "spark.request.deadline_exceeded"


class IdentityError(SparkError):
    """A credential was absent, malformed, or unrecognised. Never says which."""

    code: ClassVar[str] = "spark.request.identity"


class LimitExceededError(SparkError):
    """A hard request limit — body size, inflight window — was exceeded."""

    code: ClassVar[str] = "spark.request.limit_exceeded"


# --- contract violations ---------------------------------------------------


class ProtocolViolationError(SparkError):
    """An implementation broke a contract this runtime relies on.

    A runner that ignores cancellation, a manifest that contradicts ``describe()``,
    a lease renewed after expiry. Distinct from an ordinary failure because the
    correct response is to quarantine the offender, not to retry it.
    """

    code: ClassVar[str] = "spark.contract.violation"


class UnwrapError(SparkError):
    """``unwrap()`` was called on an ``Err``. Always a programming error."""

    code: ClassVar[str] = "spark.contract.unwrap"
