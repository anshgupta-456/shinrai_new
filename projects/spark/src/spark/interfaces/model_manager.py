"""Model identity, aliasing, and residency.

Three protocols with one dividing line between them: the registry knows what exists,
the alias table knows what clients mean, and the residency controller knows what is
currently in memory. Collapsing any two of them is how a client ends up pinned to a
digest, or how a model is "unloaded" while still holding its bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from spark.common.context import Deadline
from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Outcome
from spark.common.units import Bytes, Millis
from spark.interfaces.plugin import ManifestError, SignatureError
from spark.interfaces.runner import ModelRunner


class ResidencyState(StrEnum):
    """The states a model can be in, and the reason there are nine of them.

    Collapsing ``RESERVED``/``LOADING``/``WARMING`` into a single "loading" loses the
    distinction that matters operationally: memory is already committed in the first,
    being written in the second, and being validated in the third. Only the third is
    safe to abandon cheaply.
    """

    ABSENT = "absent"
    VALIDATING = "validating"
    RESERVED = "reserved"
    LOADING = "loading"
    WARMING = "warming"
    READY = "ready"
    DRAINING = "draining"
    QUARANTINED = "quarantined"
    FAILED = "failed"

    @property
    def holds_memory(self) -> bool:
        """States in which a reservation exists and must be released on teardown."""
        return self in _MEMORY_HOLDING

    @property
    def can_serve(self) -> bool:
        return self is ResidencyState.READY


_MEMORY_HOLDING = frozenset(
    {
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
        ResidencyState.DRAINING,
    }
)


class EnableFailure(StrEnum):
    UNKNOWN_DIGEST = "unknown_digest"
    UNSIGNED = "unsigned"
    INVALID_MANIFEST = "invalid_manifest"
    NO_MEMORY = "no_memory"
    LOAD_FAILED = "load_failed"
    QUARANTINED = "quarantined"
    ALREADY_RESIDENT = "already_resident"
    SHUTTING_DOWN = "shutting_down"
    CAPACITY_EXCEEDED = "capacity_exceeded"


@dataclass(frozen=True, slots=True)
class DiscoveredPlugin:
    digest: ModelDigest
    locator: str
    signed: bool
    declared_bytes: Bytes


@dataclass(frozen=True, slots=True)
class RunnerHandle:
    """A reference to a runner that is ready to serve, plus how to check it still is.

    Carries the fence so a handle cached across a residency change is detectably
    stale rather than silently wrong.
    """

    digest: ModelDigest
    runner: ModelRunner
    fence: int
    max_concurrent_sequences: int = 100


@dataclass(frozen=True, slots=True)
class EnableError:
    failure: EnableFailure
    code: str


@dataclass(frozen=True, slots=True)
class DrainReport:
    """What happened when a model was asked to stop accepting work.

    ``abandoned`` is reported rather than hidden: a drain that hit its deadline with
    work in flight is a fact operators need, not an error to swallow.
    """

    digest: ModelDigest
    completed: int
    abandoned: int
    took_ms: Millis

    @property
    def clean(self) -> bool:
        return self.abandoned == 0


@dataclass(frozen=True, slots=True)
class UnknownAlias:
    alias: ModelAlias


@dataclass(frozen=True, slots=True)
class ConflictError:
    """An alias flip lost a race. Reported with both fences so the caller can retry."""

    expected_fence: int
    actual_fence: int


@dataclass(frozen=True, slots=True)
class NoPreviousVersion:
    alias: ModelAlias


class ModelRegistry[M](Protocol):
    """What models exist. Generic in the manifest type, so ``interfaces`` stays a leaf."""

    async def discover(self) -> tuple[DiscoveredPlugin, ...]: ...

    async def manifest(self, digest: ModelDigest) -> Outcome[M, ManifestError]: ...

    async def verify_signature(self, digest: ModelDigest) -> Outcome[None, SignatureError]:
        """Separate from ``manifest`` so a parse failure and a trust failure cannot be
        confused by a caller handling only one of them."""


class AliasTable(Protocol):
    """Clients name aliases; only the manager knows digests.

    The indirection is what makes a model upgrade a server-side operation. If clients
    named digests, every upgrade would require a coordinated client change.
    """

    async def resolve(self, alias: ModelAlias) -> Outcome[ModelDigest, UnknownAlias]: ...

    async def flip(
        self, alias: ModelAlias, to: ModelDigest, *, fence: int
    ) -> Outcome[None, ConflictError]:
        """Atomic under concurrent flips. The fence is compare-and-swap, not advice."""

    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, NoPreviousVersion]:
        """One step back. Deeper history would imply the alias table is a version
        store, which it is not — the registry holds versions."""


class ModelAdmin(Protocol):
    """The operator surface the admin routes drive.

    Declared so ``gateway`` can depend on a Protocol rather than on ``ModelManager``: only
    ``bootstrap`` may know a concrete type, and the admin routes were previously typed as
    ``Callable[..., Any]`` — which type-checks against anything, including the object that was
    actually passed, and so said nothing at all.
    """

    async def enable(self, digest: ModelDigest) -> Outcome[RunnerHandle, EnableError]: ...

    async def disable(self, digest: ModelDigest) -> None: ...

    async def swap(
        self, alias: ModelAlias, to: ModelDigest
    ) -> Outcome[RunnerHandle, EnableError | ConflictError]:
        """Promote a version behind an alias: health first, pointer second.

        No deadline, deliberately. ``swap`` does not drain the outgoing model — it leaves it
        resident so a rollback is a pointer flip rather than a minutes-long reload — so there
        is nothing here for a deadline to bound.
        """

    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, EnableError]: ...

    async def ensure_ready(self, alias: ModelAlias) -> Outcome[RunnerHandle, EnableError]:
        """B2 request-path residency: resolve alias, promote if ABSENT, else refuse.

        Single-flight under the manager lock — concurrent callers for the same cold alias
        share one enable. Unknown aliases fail closed (never silently remapped).
        """
        ...


class ResidencyController(Protocol):
    async def state(self, digest: ModelDigest) -> ResidencyState: ...

    async def enable(self, digest: ModelDigest) -> Outcome[RunnerHandle, EnableError]: ...

    async def drain(self, digest: ModelDigest, deadline: Deadline) -> DrainReport:
        """Stop admitting, let in-flight work finish, report what did not."""

    async def disable(self, digest: ModelDigest) -> None:
        """Process-granular. Object deletion does not return memory.

        An allocator that has handed pages to a framework's caching allocator keeps
        them; only ending the process the runner lives in actually returns them to the
        pool. Anything else is a leak that looks like a successful unload.
        """
