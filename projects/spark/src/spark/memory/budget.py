"""``InMemoryBudgetManager``: the single authority on device memory.

The shape of this class is a direct response to the defect the feasibility review found
in the original GPU resource manager: it was an **advisory ledger**. Callers could ask
how much memory was free and then allocate on their own judgement, which means the ledger
described the past rather than governing the present — and two callers reading "8 GB
free" at the same moment both proceed, both allocate, and the process dies.

So there is no way to ask. The only questions this object answers are "may I have this
many bytes" and "is this holder still current", and both are answered atomically. The
utilisation figures an operator needs do exist, in :mod:`spark.memory.snapshot`, reachable
only through a method that is deliberately absent from the ``MemoryBudgetManager``
Protocol — observable for humans, unqueryable for allocators.

Phase 1 tracks bytes rather than allocating them. That is not a stub: every decision rule
here — pool ceilings, the untouchable reserve, the per-tenant share, the lease limit, the
over-run tolerance, the expiry semantics — is the real policy, and Phase 2 replaces only
the part that touches the device. The interface is proven GPU-independent by the fact that
this file, and the CI contract over it, contain no GPU at all.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.errors import ConfigurationError, ProtocolViolationError
from spark.common.ids import ComponentId, LeaseId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis
from spark.health import probes
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.memory import (
    Denial,
    DenialReason,
    PoolId,
    Quarantine,
    QuarantineReason,
    Reservation,
    ReservationRequest,
)
from spark.interfaces.metrics import MetricsSink
from spark.memory.leases import Lease, LeaseTable, TTLSweeper
from spark.memory.snapshot import MemorySnapshot, PoolUsage
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "memory.budget"
BUDGET_ID: Final = ComponentId(COMPONENT)

RESERVATIONS: Final = metric_name("memory", "reservations_total")
DENIALS: Final = metric_name("memory", "denials_total")
OUTSTANDING: Final = metric_name("memory", "outstanding_bytes")
LIVE_LEASES: Final = metric_name("memory", "leases")
LEASE_AGE: Final = metric_name("memory", "lease_age_seconds")
QUARANTINES: Final = metric_name("memory", "quarantines_total")
RECLAIMED: Final = metric_name("memory", "leases_reclaimed_total")
UTILISATION: Final = metric_name("memory", "utilisation_ratio")

GRANTED: Final = "granted"
DENIED: Final = "denied"

_AGE_BUCKETS: Final = (0.1, 1.0, 5.0, 30.0, 60.0, 300.0, 900.0, 3600.0)
"""Reaches an hour on purpose: the interesting question about lease age is not the median
but whether anything is living far longer than its TTL suggests it should."""

DRAINING: Final = "draining"
SWEEPER_STOPPED: Final = "sweeper_stopped"
PRESSURE: Final = "memory_pressure"

PRESSURE_RATIO: Final = 0.9
"""Above this, readiness reports DEGRADED. Not FAILING: the runtime can still serve, and
removing it from rotation would move the load to another node that is probably just as
busy. Degraded is the signal a desktop should slow down on."""

_PERCENT: Final = 100.0


@dataclass(frozen=True, slots=True)
class BudgetPolicy:
    """The numbers the manager enforces, decoupled from where they came from.

    A plain dataclass rather than the settings object: ``spark.memory`` is forbidden from
    importing ``spark.config`` by an architecture contract, because a module that can read
    the global configuration is a module that cannot be tested without one. ``bootstrap``
    translates settings into this.
    """

    total_device_bytes: Bytes
    reserve_bytes: Bytes
    """Never allocated. Fragmentation, allocator overhead, and the cost of failing
    gracefully all come out of this."""

    kv_pool_bytes: Bytes
    lease_ttl: Millis
    max_leases: int
    overrun_tolerance_pct: float
    max_tenant_share_pct: float
    """The largest share of allocatable KV a single tenant may hold.

    Below 100 on purpose. A tenant is a desktop, and one desktop opening long sessions
    until the pool is full does not fail — it succeeds, and every other desktop is then
    refused. A cap costs the first tenant nothing it will notice and guarantees the second
    one a foothold.
    """

    weights_pool_bytes: Bytes | None = None
    """Ceiling for model weights across every declared tier, resident or not.

    ``None`` keeps the Phase 1 behaviour — bounded only by ``allocatable`` — and is
    correct while nothing loads. From Phase 2 it must be set, because the engine
    pre-allocates its KV pool at startup and unload does not return memory to it (B8):
    a warm or on-demand model can only load later if its bytes were withheld from the
    pool earlier, and this ceiling is the withholding.

    Optional at the end of the field list rather than beside ``kv_pool_bytes`` where it
    belongs conceptually, because a dataclass cannot carry a defaulted field before a
    required one. Every caller passes it by keyword, so the reading order is the only
    thing that suffers.
    """

    activation_pool_bytes: Bytes | None = None
    """Ceiling for activation and prefill workspace. Same ``None`` semantics.

    Bounded here as well as by the scheduler's inflight window, because the two limits
    protect different things: the scheduler caps how many requests are in flight, and
    this caps what they may hold when a chunked prefill runs at maximum width.
    """

    external_reserved_bytes: Bytes = Bytes(0)
    """CONFIGURED carve-out for GPU work Spark does not manage (e.g. service-owned OCR).

    Subtracted from allocatable alongside ``reserve_bytes``. Never invents NVML; if an
    external job co-resides on the same device, the operator must declare this so Spark
    stays inside its managed budget. Default zero preserves historical configs.
    """

    physical_hbm_bytes: Bytes | None = None
    """Optional physical HBM size for status reporting only (CONFIGURED).

    ``None`` means UNAVAILABLE — never fabricate NVML. Admission uses
    ``total_device_bytes`` / pools, not this field.
    """

    def __post_init__(self) -> None:
        if self.total_device_bytes <= 0:
            raise ConfigurationError("total_device_bytes must be positive")
        if self.reserve_bytes <= 0:
            raise ConfigurationError(
                "reserve_bytes must be positive; a device with no reserve fails by "
                "out-of-memory kill instead of by denial"
            )
        if int(self.external_reserved_bytes) < 0:
            raise ConfigurationError("external_reserved_bytes must be non-negative")
        if self.physical_hbm_bytes is not None and int(self.physical_hbm_bytes) <= 0:
            raise ConfigurationError(
                "physical_hbm_bytes must be positive when declared; omit it when unknown"
            )
        committed = (
            int(self.reserve_bytes)
            + int(self.kv_pool_bytes)
            + int(self.weights_pool_bytes or 0)
            + int(self.activation_pool_bytes or 0)
            + int(self.external_reserved_bytes)
        )
        if committed > self.total_device_bytes:
            raise ConfigurationError(
                f"reserve ({self.reserve_bytes}) + kv_pool ({self.kv_pool_bytes}) + "
                f"weights_pool ({self.weights_pool_bytes}) + activation_pool "
                f"({self.activation_pool_bytes}) + external_reserved "
                f"({self.external_reserved_bytes}) sum to {committed}, which exceeds "
                f"total ({self.total_device_bytes})"
            )
        for name, value in (
            ("weights_pool_bytes", self.weights_pool_bytes),
            ("activation_pool_bytes", self.activation_pool_bytes),
        ):
            if value is not None and value <= 0:
                raise ConfigurationError(
                    f"{name} must be positive when declared; omit it to leave the pool "
                    f"bounded by the device"
                )
        if self.lease_ttl <= 0:
            raise ConfigurationError("lease_ttl must be positive; leases must expire")
        if self.max_leases <= 0:
            raise ConfigurationError("max_leases must be positive")
        if not 0.0 <= self.overrun_tolerance_pct < _PERCENT:
            raise ConfigurationError("overrun_tolerance_pct must be in [0, 100)")
        if not 0.0 < self.max_tenant_share_pct <= _PERCENT:
            raise ConfigurationError("max_tenant_share_pct must be in (0, 100]")

    @property
    def allocatable(self) -> Bytes:
        """Everything the manager may hand out, across all pools."""
        return Bytes(
            max(
                0,
                int(self.total_device_bytes)
                - int(self.reserve_bytes)
                - int(self.external_reserved_bytes),
            )
        )

    @property
    def safety_reserve_bytes(self) -> Bytes:
        """Untouchable Spark reserve (fragmentation / fail-closed headroom)."""
        return self.reserve_bytes

    def ceiling(self, pool: PoolId) -> Bytes:
        """Each pool's ceiling, falling back to the device for any left undeclared.

        KV is capped because it grows *during* a request: a burst, left uncapped, can
        starve the weights of a model that is mid-load, which fails in the least
        recoverable way available — a half-resident model holding memory it cannot use.

        Weights and activation now carry ceilings too, and the reason is the mirror
        image. The original note here said weights are "reserved once and known
        exactly", which is true of one model and false of a residency plan: a warm or
        on-demand model is *not* reserved until it loads, and by then the KV pool has
        been pre-allocated and will not give anything back (B8). Capping weights is how
        those bytes stay unspent while nobody is using them. The ceiling also turns a
        registry that declares more weights than the deployment budgeted into a denial
        at reservation time — ``pool_exhausted``, naming the limit that was actually met
        — instead of an out-of-memory kill during the load.

        Scratch stays uncapped. It is genuinely transient, bounded by the inflight
        window, and giving it a ceiling would be a number with no way to choose it.
        """
        if pool is PoolId.KV:
            return self.kv_pool_bytes
        if pool is PoolId.WEIGHTS and self.weights_pool_bytes is not None:
            return self.weights_pool_bytes
        if pool is PoolId.ACTIVATION and self.activation_pool_bytes is not None:
            return self.activation_pool_bytes
        return self.allocatable

    def tenant_ceiling(self, pool: PoolId) -> Bytes | None:
        """``None`` where no per-tenant rule applies.

        KV only. It is the one pool whose occupancy outlives a single request, so it is
        the only one a tenant can accumulate in. Applying a share cap to weights would be
        actively wrong: weights are shared infrastructure, and charging them to whichever
        tenant happened to trigger the load would deny the second tenant the very model
        they both intend to use.

        A share of 100 % means there is no rule, not a rule that happens to coincide with
        the pool ceiling. The distinction is visible in the denial: a tenant that filled
        the pool alone should be told ``pool_exhausted``, which is true and actionable,
        rather than ``over_tenant_quota``, which would name a limit nobody configured.
        """
        if pool is not PoolId.KV or self.max_tenant_share_pct >= _PERCENT:
            return None
        return Bytes(int(int(self.kv_pool_bytes) * self.max_tenant_share_pct / _PERCENT))

    def overrun_limit(self, reserved: Bytes) -> Bytes:
        """The most a holder may actually use before it is quarantined."""
        return Bytes(int(int(reserved) * (1.0 + self.overrun_tolerance_pct / _PERCENT)))


class InMemoryBudgetManager:
    """A ``MemoryBudgetManager``, a ``Component`` and a ``HealthProvider``."""

    def __init__(
        self,
        policy: BudgetPolicy,
        clock: Clock,
        metrics: MetricsSink,
        *,
        sweep_interval: Millis | None = None,
        logger: Any | None = None,
    ) -> None:
        self._policy = policy
        self._clock = clock
        self._metrics = metrics
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._leases = LeaseTable(clock)
        # Four sweeps per TTL. One sweep per TTL would let a lease live up to twice its
        # stated lifetime, which makes the TTL a suggestion; much finer buys nothing,
        # because the sweeper is a backstop and not the release path.
        interval = (
            sweep_interval
            if sweep_interval is not None
            else Millis(max(1, int(policy.lease_ttl) // 4))
        )
        self._sweeper = TTLSweeper(self.sweep_expired, clock, interval=interval, logger=self._log)
        # Guards every mutation. There is no `await` inside the critical sections today,
        # so on a single event loop the invariant would hold without it — which is exactly
        # why the lock is here: the guarantee must not silently depend on nobody ever
        # adding one.
        self._lock = asyncio.Lock()
        self._started = False
        self._draining = False

    @property
    def component_id(self) -> ComponentId:
        return BUDGET_ID

    # -- lifecycle ---------------------------------------------------------------------

    async def start(self) -> None:
        if self._started:
            return
        await self._sweeper.start()
        self._started = True
        self._publish()
        self._log.info(
            "budget_started",
            component=COMPONENT,
            total=int(self._policy.total_device_bytes),
            reserve=int(self._policy.reserve_bytes),
            kv_pool=int(self._policy.kv_pool_bytes),
            max_leases=self._policy.max_leases,
        )

    async def stop(self, deadline: Deadline) -> None:
        """Refuse new reservations, then stop sweeping.

        Live leases are deliberately *not* released. On this path the process is exiting
        and every byte goes with it, so walking the table would be ceremony — and worse,
        it would be ceremony on a deadline, competing with the teardown that does matter.
        """
        self._draining = True
        await self._sweeper.stop(deadline)
        self._log.info("budget_stopped", component=COMPONENT, outstanding_leases=len(self._leases))

    # -- the authority -----------------------------------------------------------------

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        if req.requested <= 0:
            raise ProtocolViolationError(
                f"reservation must be for a positive number of bytes, got {req.requested}"
            )
        async with self._lock:
            denial = self._refuse(req)
            if denial is not None:
                self._metrics.counter(
                    RESERVATIONS, {"pool": req.pool.value, "outcome": DENIED}
                ).inc()
                self._metrics.counter(
                    DENIALS, {"pool": req.pool.value, "reason": denial.reason.value}
                ).inc()
                self._log.info(
                    "reservation_denied",
                    component=COMPONENT,
                    pool=req.pool.value,
                    reason=denial.reason.value,
                    workload=req.workload.value,
                    requested=int(req.requested),
                    would_need=int(denial.would_need),
                    retry_after_ms=(
                        int(denial.retry_after_ms) if denial.retry_after_ms is not None else None
                    ),
                )
                return Err(denial)

            ttl = req.ttl if req.ttl > 0 else self._policy.lease_ttl
            lease = self._leases.issue(req.tenant, req.pool, req.requested, ttl)
            self._metrics.counter(RESERVATIONS, {"pool": req.pool.value, "outcome": GRANTED}).inc()
            self._publish()
            self._log.debug(
                "reservation_granted",
                component=COMPONENT,
                pool=req.pool.value,
                workload=req.workload.value,
                reserved=int(lease.reserved),
                fence=lease.fence,
                leases=len(self._leases),
            )
            return Ok(_reservation(lease))

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        """Reconcile a reservation against reality.

        A holder that used materially more than it declared is quarantined rather than
        tolerated, because every admission decision after it was computed from that
        declaration. The bytes are still charged at the actual figure: the ledger tracks
        reality, not permission, and refusing to record an over-run would leave every
        later decision wrong in the same direction.
        """
        if actual_bytes < 0:
            raise ProtocolViolationError(f"actual_bytes must not be negative, got {actual_bytes}")
        async with self._lock:
            held = self._leases.get(lease)
            if held is None:
                return self._quarantine(QuarantineReason.UNKNOWN_LEASE, Bytes(0), actual_bytes)
            if held.committed is not None:
                return self._quarantine(
                    QuarantineReason.ALREADY_COMMITTED, held.reserved, actual_bytes
                )

            self._leases.settle(held, actual_bytes)
            self._publish()

            if actual_bytes > self._policy.overrun_limit(held.reserved):
                self._log.error(
                    "reservation_overrun",
                    component=COMPONENT,
                    pool=held.pool.value,
                    declared=int(held.reserved),
                    actual=int(actual_bytes),
                    tolerance_pct=self._policy.overrun_tolerance_pct,
                )
                return self._quarantine(QuarantineReason.OVER_RUN, held.reserved, actual_bytes)
            return Ok(None)

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        """Idempotent by contract.

        Cancellation and the sweeper race by design — the cancelled request releases its
        own lease while the sweeper may already have reclaimed it — and both paths have to
        be safe. Making a double release an error would turn a normal race into an alarm.
        """
        async with self._lock:
            removed = self._leases.drop(lease)
            if removed is None:
                return
            self._observe_age(removed, "released")
            self._publish()
            if not zeroize and removed.pool is PoolId.KV:
                # Loud, because KV holds decoded user content. Phase 1 has no device
                # memory to wipe, so the only honest thing to do about the flag is to
                # record when a caller declines it.
                self._log.warning(
                    "kv_released_without_zeroize", component=COMPONENT, pool=removed.pool.value
                )

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        async with self._lock:
            if self._draining:
                return Err(self._denial(DenialReason.SHUTTING_DOWN, Bytes(0), retryable=False))
            held = self._leases.get(lease)
            if held is None:
                return Err(self._denial(DenialReason.UNKNOWN_LEASE, Bytes(0), retryable=False))
            if held.expired(self._clock):
                # Reclaim it here rather than leaving it for the sweeper: the holder has
                # just proved it is alive but late, and letting it renew would make the
                # TTL unenforceable at exactly the moment it matters.
                self._leases.drop(held.id)
                self._observe_age(held, "expired")
                self._publish()
                return Err(self._denial(DenialReason.LEASE_EXPIRED, held.reserved, retryable=False))
            return Ok(_reservation(self._leases.renew(held)))

    async def check_fence(self, lease: LeaseId, fence: int) -> Outcome[None, Quarantine]:
        """The write-path guard: is this holder still the current one?

        Not on the ``MemoryBudgetManager`` Protocol, and that is a considered choice. In
        Phase 2 the fence is checked *inside* the allocator, on the same critical section
        that performs the write, because a check on this side of a socket is a check that
        can be raced. Exposing it as a required method would invite a caller to satisfy
        itself here and then write — which is the advisory-ledger mistake wearing a
        different hat. It exists now so that the fence has a specified meaning and a test.
        """
        async with self._lock:
            held = self._leases.get(lease)
            if held is None:
                return self._quarantine(QuarantineReason.UNKNOWN_LEASE, Bytes(0), Bytes(0))
            if held.fence != fence:
                self._log.error(
                    "stale_fence",
                    component=COMPONENT,
                    pool=held.pool.value,
                    presented=fence,
                    current=held.fence,
                )
                return self._quarantine(QuarantineReason.STALE_FENCE, held.reserved, Bytes(0))
            return Ok(None)

    async def sweep_expired(self) -> int:
        """Reclaim every lease past its TTL. Returns how many.

        The backstop for a holder that died without releasing. Called on a timer by the
        sweeper and directly by tests, so the behaviour under test is the behaviour in
        production rather than an approximation of it.
        """
        async with self._lock:
            expired = self._leases.expired()
            for lease in expired:
                self._leases.drop(lease.id)
                self._observe_age(lease, "expired")
                self._log.warning(
                    "lease_expired",
                    component=COMPONENT,
                    pool=lease.pool.value,
                    reserved=int(lease.charged),
                    ttl_ms=int(lease.ttl),
                    renewals=lease.renewals,
                )
            if expired:
                self._metrics.counter(RECLAIMED, {}).inc(len(expired))
                self._publish()
            return len(expired)

    # -- observability -----------------------------------------------------------------

    def snapshot(self) -> MemorySnapshot:
        """The operator's view. Absent from the Protocol on purpose.

        This is the asymmetry the design is built on: a human may see utilisation, an
        allocator may not. Anything that reads this and then decides for itself has
        re-created the defect the Protocol exists to prevent.
        """
        pools = {
            pool: PoolUsage(
                pool=pool,
                ceiling=self._policy.ceiling(pool),
                outstanding=self._leases.pool_bytes(pool),
                leases=self._leases.pool_leases(pool),
            )
            for pool in PoolId
        }
        return MemorySnapshot(
            total=self._policy.total_device_bytes,
            reserve=self._policy.reserve_bytes,
            allocatable=self._policy.allocatable,
            outstanding=self._leases.total_bytes(),
            pools=pools,
            leases=len(self._leases),
            tenants=self._leases.tenants(),
            oldest_lease_age=self._leases.oldest_age(),
            captured_at_ns=self._clock.now_ns(),
        )

    async def probe(self, kind: ProbeKind) -> Probe:
        if kind is ProbeKind.STARTUP:
            return (
                probes.ok(self._clock, probes.READY)
                if self._started
                else probes.failing(self._clock, probes.STARTING)
            )
        if kind is ProbeKind.LIVENESS:
            return probes.ok(self._clock, probes.RUNNING)

        if self._draining:
            return probes.failing(self._clock, DRAINING, leases=len(self._leases))
        if not self._sweeper.running:
            # A dead sweeper turns bounded lease lifetime from a correctness control into
            # a leak that nothing else reports, so it fails readiness rather than merely
            # degrading it.
            return probes.failing(self._clock, SWEEPER_STOPPED, leases=len(self._leases))

        snapshot = self.snapshot()
        if snapshot.utilisation >= PRESSURE_RATIO:
            return probes.degraded(
                self._clock, PRESSURE, utilisation=snapshot.utilisation, leases=snapshot.leases
            )
        return probes.ok(self._clock, probes.READY, utilisation=snapshot.utilisation)

    # -- internals ---------------------------------------------------------------------

    def _refuse(self, req: ReservationRequest) -> Denial | None:
        """The decision rules, in the order that yields the most informative reason.

        A table rather than a ladder of guard clauses, because the ordering *is* the design
        and a table is the only form in which it can be read as one thing. Two orderings
        matter in particular. ``REQUEST_TOO_LARGE`` precedes every capacity rule, so a
        request that could never fit is told so instead of being invited to retry forever.
        And the tenant quota precedes the pool ceiling, so a tenant that hit its own share
        while the pool still has room learns which limit it actually met.

        Every condition is a dictionary lookup or an integer comparison, so evaluating all
        six costs nothing measurable next to the clarity of having them side by side.
        """
        ceiling = int(self._policy.ceiling(req.pool))
        requested = int(req.requested)
        tenant_ceiling = self._policy.tenant_ceiling(req.pool)
        tenant_held = int(self._leases.tenant_pool_bytes(req.tenant, req.pool))

        rules: tuple[tuple[DenialReason, bool, bool], ...] = (
            (DenialReason.SHUTTING_DOWN, self._draining, False),
            (DenialReason.REQUEST_TOO_LARGE, requested > ceiling, False),
            (DenialReason.LEASE_LIMIT, len(self._leases) >= self._policy.max_leases, True),
            (
                DenialReason.OVER_TENANT_QUOTA,
                tenant_ceiling is not None and tenant_held + requested > int(tenant_ceiling),
                True,
            ),
            (
                DenialReason.POOL_EXHAUSTED,
                int(self._leases.pool_bytes(req.pool)) + requested > ceiling,
                True,
            ),
            (
                DenialReason.WOULD_BREACH_RESERVE,
                int(self._leases.total_bytes()) + requested > int(self._policy.allocatable),
                True,
            ),
        )
        for reason, breached, retryable in rules:
            if breached:
                return self._denial(reason, req.requested, retryable=retryable)
        return None

    def _denial(self, reason: DenialReason, would_need: Bytes, *, retryable: bool) -> Denial:
        # `retry_after_ms=None` is a claim, not a shrug: it means retrying identical work
        # will fail identically, which is what lets the desktop show a real error instead
        # of a spinner that never resolves.
        retry_after = self._leases.soonest_expiry_ms() if retryable else None
        return Denial(reason=reason, retry_after_ms=retry_after, would_need=would_need)

    def _quarantine(
        self, reason: QuarantineReason, declared: Bytes, actual: Bytes
    ) -> Err[Quarantine]:
        self._metrics.counter(QUARANTINES, {"reason": reason.value}).inc()
        return Err(Quarantine(reason=reason, declared=declared, actual=actual))

    def _observe_age(self, lease: Lease, outcome: str) -> None:
        age_s = int(lease.age(self._clock)) / 1000
        self._metrics.histogram(LEASE_AGE, {"outcome": outcome}, _AGE_BUCKETS).observe(age_s)

    def _publish(self) -> None:
        for pool in PoolId:
            self._metrics.gauge(OUTSTANDING, {"pool": pool.value}).set(
                int(self._leases.pool_bytes(pool))
            )
        self._metrics.gauge(LIVE_LEASES, {}).set(len(self._leases))
        allocatable = int(self._policy.allocatable)
        self._metrics.gauge(UTILISATION, {}).set(int(self._leases.total_bytes()) / allocatable)


def _reservation(lease: Lease) -> Reservation:
    return Reservation(
        lease=lease.id,
        bytes=lease.reserved,
        fence=lease.fence,
        expires_at=lease.expires_at,
        pool=lease.pool,
    )
