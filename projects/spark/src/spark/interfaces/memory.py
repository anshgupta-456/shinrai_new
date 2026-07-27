"""Memory: the interface shape *is* the enforcement.

Read :class:`MemoryBudgetManager` before adding anything here. The absence of a
``free_bytes()`` method is the single most important decision in this module, and it
is easy to undo by accident.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelAlias, ModelDigest, SessionId, TenantId
from spark.common.result import Outcome
from spark.common.units import Bytes, Millis, Tokens


class PoolId(StrEnum):
    """Memory is partitioned, not pooled globally.

    A shared pool lets a burst of KV growth starve the weights of a model that is
    mid-load, which fails in the least recoverable way available: a half-resident
    model holding memory it cannot use.
    """

    WEIGHTS = "weights"
    KV = "kv"
    ACTIVATION = "activation"
    SCRATCH = "scratch"


class DenialReason(StrEnum):
    """Why a reservation was refused. Always machine-readable, never free text.

    The desktop distinguishes 'try again shortly' from 'this will never fit', and it
    can only do that if the reason survives the trip.
    """

    NO_CAPACITY = "no_capacity"
    """Enough bytes are free in total, but not in a usable shape.

    Fragmentation. Only an allocator-backed implementation can produce this — the
    Phase 1 ledger counts bytes and has no notion of a contiguous block, and
    ``tests/unit/test_memory_budget.py`` asserts it never returns this reason. Declared
    now so that the desktop's handling of it does not have to change in Phase 2.
    """

    POOL_EXHAUSTED = "pool_exhausted"
    """The request fits the device but not the pool it asked for."""

    OVER_TENANT_QUOTA = "over_tenant_quota"
    WOULD_BREACH_RESERVE = "would_breach_reserve"

    REQUEST_TOO_LARGE = "request_too_large"
    """Larger than the pool's entire ceiling. Never satisfiable, so never retried."""

    LEASE_LIMIT = "lease_limit"
    SHUTTING_DOWN = "shutting_down"

    UNKNOWN_LEASE = "unknown_lease"
    """Renewal of a lease this manager has no record of.

    A denial rather than a quarantine: unlike ``commit``, a renewal claims nothing
    about how much memory is in use, so a holder that lost a race with the sweeper is
    mistaken rather than untrustworthy.
    """

    LEASE_EXPIRED = "lease_expired"
    """The TTL passed before the holder renewed. The bytes are already reclaimed."""


class QuarantineReason(StrEnum):
    OVER_RUN = "over_run"
    """Actual usage exceeded the reservation by more than the tolerated margin."""

    UNKNOWN_LEASE = "unknown_lease"
    STALE_FENCE = "stale_fence"
    ALREADY_COMMITTED = "already_committed"


@dataclass(frozen=True, slots=True)
class ReservationRequest:
    tenant: TenantId
    pool: PoolId
    requested: Bytes
    workload: WorkloadClass
    ttl: Millis
    """How long the holder promises to renew within. Not how long the work takes."""


@dataclass(frozen=True, slots=True)
class Reservation:
    lease: LeaseId
    bytes: Bytes
    fence: int
    """Monotonic. A holder whose lease expired and was reissued carries a stale fence,
    and every write it attempts is rejected — the alternative is two holders believing
    they own the same bytes."""
    expires_at: Deadline
    pool: PoolId


@dataclass(frozen=True, slots=True)
class Denial:
    reason: DenialReason
    retry_after_ms: Millis | None
    """None means 'not a timing problem' — retrying identical work will fail again."""
    would_need: Bytes


@dataclass(frozen=True, slots=True)
class Quarantine:
    reason: QuarantineReason
    declared: Bytes
    actual: Bytes


@dataclass(frozen=True, slots=True)
class KVHandle:
    """A live KV allocation for one sequence. Ephemeral by construction."""

    session: SessionId
    lease: LeaseId
    admitted_tokens: Tokens
    expires_at: Deadline


class MemoryBudgetManager(Protocol):
    """The single authority on device memory.

    DESIGN RULE — do not add a ``free_bytes()`` to this Protocol. Exposing free memory
    as a queryable number lets callers decide for themselves, which is exactly the
    advisory-ledger defect that makes a GPU resource manager unenforceable. Callers
    may only *ask for* memory and be told yes or no.

    A snapshot of utilisation does exist, in ``memory.snapshot``, and is returned only
    by a metrics call. That asymmetry — observable for humans, unqueryable for
    allocators — is the whole point.
    """

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        """Atomically reserve, or refuse with a machine-readable reason."""

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        """Reconcile a reservation against reality.

        A runner that reports actual usage materially above its reservation is
        quarantined rather than tolerated: an under-declaring plugin makes every
        subsequent admission decision wrong.
        """

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        """Idempotent. Releasing an unknown or expired lease is not an error —
        cancellation and the TTL sweeper race by design, and both must be safe."""

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        """Leases expire. A holder that stops renewing loses the reservation.

        This is what makes a crashed or wedged holder recoverable without anyone
        noticing it died.
        """


class KVSpec(Protocol):
    """The two KV terms a cost model needs from a manifest.

    Declared structurally rather than as ``ModelManifest`` so that ``interfaces``
    stays a leaf: the concrete manifest lives in ``models`` and satisfies this by
    having the fields, with no import in this direction.
    """

    @property
    def kv_bytes_per_token(self) -> Bytes: ...

    @property
    def kv_seq_const_bytes(self) -> Bytes: ...


class KVSpecSource(Protocol):
    """Resolves the KV terms of whatever model an alias currently points at.

    Admission has to price a request before it can reserve for it, and pricing needs
    the two terms from that specific model's manifest. It cannot import the manifest:
    ``scheduler`` may not depend on ``models``, deliberately, so that the scheduler
    stays testable without a registry. This Protocol is the seam — admission asks for a
    ``KVSpec``, and only ``bootstrap`` knows that the answer comes from an alias table
    and a registry.

    Returning ``None`` means the alias resolves to nothing loadable. Admission refuses
    the request rather than substituting a default, because a default here is a guess
    about how much memory to grant, and the two ways of guessing wrong are a rejected
    request that would have fit and an out-of-memory kill that takes every other
    tenant's work with it.
    """

    async def kv_spec(self, alias: ModelAlias) -> KVSpec | None: ...


class KVCostModel(Protocol):
    """Pure arithmetic over a manifest. No GPU, fully testable in Phase 1."""

    def sequence_bytes(self, spec: KVSpec, n_tokens: Tokens) -> Bytes:
        """``n_tokens * kv_bytes_per_token + kv_seq_const_bytes``.

        Both terms are mandatory. The constant term is the interleaved-sliding-window
        local cost and dominates for short sequences — omitting it under-counts a 4k
        session by roughly 70 %, which is precisely the size of session the product
        creates most of.
        """

    def admit_estimate(self, spec: KVSpec, sequences: tuple[Tokens, ...]) -> Bytes:
        """Cost of admitting a batch. The constant term is charged per sequence."""


class KVBudget(Protocol):
    """The KV-facing API. Shaped now, backed by a real allocator later."""

    async def try_admit_sequence(
        self, ctx: RequestContext, model: ModelDigest, est_tokens: Tokens
    ) -> Outcome[KVHandle, Denial]: ...

    async def release_sequence(self, handle: KVHandle) -> None: ...

    async def sweep_expired(self, ttl: Millis) -> int:
        """Bounded KV lifetime, enforced. Returns how many sequences were reclaimed.

        A sequence nobody released is the mechanism by which a stateless server
        accumulates state, so the sweep is a correctness control rather than
        housekeeping.
        """
