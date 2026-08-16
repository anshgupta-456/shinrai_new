"""``ModelManager``: the one place that decides a model may serve.

Everything below it answers a narrower question. The registry knows what exists, the alias
table knows what clients mean, residency knows what is in memory, the budget knows whether
bytes are available, and reconciliation knows whether a runner told the truth. None of them can
decide to put a model into service, because that decision is exactly the conjunction of all
five — and a component that could take it alone would be taking it on partial information.

The sequence is the design, so it is worth reading as one thing:

1. **Validate.** The manifest must be in the catalog, which means it parsed and its signature
   verified. Nothing is reserved yet, so this stage is free to abandon.
2. **Reserve.** Ask the budget for the declared weight bytes. A denial ends the attempt here,
   before a runner process exists — which is the whole reason memory is reserved before load
   rather than measured after it.
3. **Load.** The runner maps weights and reports what it *actually* took.
4. **Reconcile.** Compare the report against the manifest. This is the last moment before
   traffic at which an under-declaring plugin can be caught, and it is the only moment at which
   the evidence exists.
5. **Warm, then publish.** Only after all of the above does the alias move, and it moves as a
   single compare-and-swap.

The ordering has one property worth stating explicitly: **no client is ever pointed at a model
that has not completed every step**. A swap that flipped the alias first and validated after
would serve requests from a model that might be about to be quarantined, and the requests it
served would be indistinguishable from good ones.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline, WorkloadClass
from spark.common.errors import ConfigurationError
from spark.common.ids import ComponentId, ModelAlias, ModelDigest, TenantId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos
from spark.health import probes
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.memory import (
    DenialReason,
    MemoryBudgetManager,
    PoolId,
    Reservation,
    ReservationRequest,
)
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import (
    ConflictError,
    DrainReport,
    EnableError,
    EnableFailure,
    ResidencyState,
    RunnerHandle,
)
from spark.interfaces.runner import LoadProfile, LoadResult, ModelRunner
from spark.models.aliases import InMemoryAliasTable
from spark.models.manifest import ModelManifest, RunnerKind
from spark.models.reconcile import Finding, ReconcilePolicy, digest_disagreement, reconcile
from spark.models.registry import DiscoveryReport, PluginRegistry, RegistryEntry
from spark.models.residency import (
    InflightTracker,
    Record,
    ResidencyMachine,
    await_idle,
    drain_report,
    quarantine_reason,
)
from spark.models.residency_policy import EvictionCandidate, ResidencyPolicy, is_llm_resident
from spark.observability.logging import get_logger
from spark.observability.metrics import (
    O2_KV_OCCUPANCY_AT_LOAD_SUFFIX,
    O2_LOAD_SECONDS_SUFFIX,
    O2_WEIGHT_BYTES_SUFFIX,
    metric_name,
)
from spark.plugins.args import resolve_engine_argv
from spark.plugins.artefact import resolve_mmproj_artefact, resolve_model_artefact

COMPONENT: Final = "models.manager"
MANAGER_ID: Final = ComponentId(COMPONENT)
PROCESS_FLOOR_BYTES: Final = 670_092_256
"""Once-per-process engine floor reserved on every enable, on top of declared weights.

The H200 phase-2 sweep (2026-07-31) measured **626052064** at ``-np ≥ 4`` and **670092256**
at ``-np 1`` — the low-end allocator slack. Admission must cover the worst case: under-reserving
by the 44 MiB gap is an over-commit that surfaces as an OOM under single-slot loads, not as a
clean refusal. The np≥4 figure stays in the measurement reconstruction tests; this constant is
the reservation floor."""

ENABLES: Final = metric_name("plugins", "enables_total")
LOAD_SECONDS: Final = metric_name("plugins", O2_LOAD_SECONDS_SUFFIX)
WEIGHT_BYTES: Final = metric_name("plugins", O2_WEIGHT_BYTES_SUFFIX)
KV_OCCUPANCY_AT_LOAD: Final = metric_name("plugins", O2_KV_OCCUPANCY_AT_LOAD_SUFFIX)
DRAINS: Final = metric_name("plugins", "drains_total")
PROMOTIONS: Final = metric_name("plugins", "residency_promotions_total")
MODEL_PROMOTIONS: Final = metric_name("model", "promotions_total")
MODEL_EVICTIONS: Final = metric_name("model", "evictions_total")
MODEL_EVICTION_BLOCKED_INFLIGHT: Final = metric_name(
    "model", "eviction_blocked_inflight_total"
)
WEIGHT_LEASE_RENEWS: Final = metric_name("model", "weight_lease_renews_total")
WEIGHT_LEASE_REBINDS: Final = metric_name("model", "weight_lease_rebinds_total")
WEIGHT_ACCOUNTING_DIVERGENCE: Final = metric_name(
    "model", "weight_accounting_divergence_total"
)
RECOVER_RELOADS: Final = metric_name("engine", "recover_reloads_total")
"""B2 request-path residency outcomes: already_ready | requested | ready | failed."""

_LOAD_BUCKETS: Final = (1.0, 5.0, 15.0, 30.0, 60.0, 120.0, 300.0)
"""Seconds. Reaches five minutes because loading a 15 GB model from a cold page cache is
genuinely slow, and a histogram that saturates tells an operator nothing about whether the
load is slow or stuck."""

RunnerFactory = Callable[[ModelDigest], Awaitable[ModelRunner]]
"""How a runner is obtained for a digest.

A callable rather than a Protocol with one method, and injected rather than constructed here:
``spark.models`` and ``spark.plugins`` are independent layers by contract, so the manager must
not know whether a runner is in-process or reached over a socket. That independence is what
makes the Phase 2 out-of-process runner a wiring change."""


@dataclass(frozen=True, slots=True)
class ManagerPolicy:
    """The manager's own knobs, translated from settings by ``bootstrap``."""

    weights_lease_ttl: Millis = Millis(300_000)
    """How long a weights reservation lives between renewals.

    Long relative to a KV lease, because weights are renewed by a background reconciliation
    tick rather than by request traffic. Still bounded: a manager that crashed mid-load must
    not leave its reservation held forever, and the TTL is the only thing that guarantees it
    does not."""

    load_deadline: Millis = Millis(600_000)
    reconcile: ReconcilePolicy = field(default_factory=ReconcilePolicy)
    forbidden_flags: tuple[str, ...] = ("--swa-full",)
    kv_pool_bytes: Bytes = Bytes(0)

    max_llm_residents: int = 1
    """B1's single-engine topology, as a configuration invariant rather than a remembered rule."""

    max_non_llm_residents: int = 4
    """Bounded separately from LLMs, because they are small and hold no conversational KV.
    One shared cap rather than per-kind caps: the runtime must not know what kinds exist."""

    eviction_tick_ms: Millis = Millis(5_000)

    evict_drain_grace: Millis = Millis(5_000)
    """How long an automatic eviction waits for in-flight work before abandoning it. Separate
    from ``load_deadline`` because an eviction that hangs is worse than one that gives up."""

    eviction_enabled: bool = False
    """⚠ **Defaults off, and the default is the test path, not the deployment path.**

    ``bootstrap`` sets this from settings, where it defaults **on**. Constructing a
    ``ManagerPolicy`` directly — which only tests do — gets a manager whose behaviour is
    byte-identical to Phase 2's, and that is deliberate: the eviction loop parks a waiter on
    the clock for as long as the manager lives, and a `FakeClock` test that synchronises on
    ``clock.sleepers`` cannot distinguish that waiter from the one it is waiting for. Enabling
    it by default here silently broke `test_draining_past_its_deadline_reports_what_it_abandoned`
    — the barrier passed before `drain` had slept, the advance fired into the void, and the
    suite hung rather than failed.

    `test_config_loader.py` asserts the deployment path turns it on, so the two defaults
    disagreeing is a stated arrangement with a test on it, not a drift."""

    weights_lease_renewal_enabled: bool = False
    """⚠ **Defaults off for the same FakeClock reason as ``eviction_enabled``.**

    Deployment ``bootstrap`` turns this **on**. Without renewal, the engine sweeper expires
    WEIGHTS leases after ``weights_lease_ttl`` while residency stays READY — operators then
    see ``weights_committed_bytes=0`` with models pinned (the multidomain stress gap)."""

    engine_port_base: int = 8080
    """First ``--port`` handed to a non-null runner argv.

    Every enable that starts an engine server needs a distinct loopback port. Without a
    monotonic allocator, co-resident genius + embed + rerank all bind 8080 and the second
    load fails as a readiness timeout — which presents as "model broken" rather than "port
    collision". Tests that patch argv themselves are unaffected.

    Named for the role rather than the engine: `test_no_model_specific_logic.py` forbids a
    model or engine family name anywhere in the control plane, and it caught this docstring."""

    autoload_aliases: tuple[str, ...] = ()
    """Boot-time promote for **already-bound** aliases only (never invent). Empty by default;
    H200 B1 still uses admin flip; request-path ``ensure_ready`` remains the request seam."""

    reload_on_engine_recover: bool = True
    """Re-enable digests that were READY before an engine LOST→restart cycle."""

    def __post_init__(self) -> None:
        if self.weights_lease_ttl <= 0:
            raise ConfigurationError("weights_lease_ttl must be positive")
        if self.load_deadline <= 0:
            raise ConfigurationError("load_deadline must be positive")
        if self.eviction_tick_ms <= 0:
            raise ConfigurationError("eviction_tick_ms must be positive")
        if self.evict_drain_grace <= 0:
            raise ConfigurationError("evict_drain_grace must be positive")
        if self.max_llm_residents < 1:
            raise ConfigurationError("max_llm_residents must be at least 1")
        if self.max_non_llm_residents < 0:
            raise ConfigurationError("max_non_llm_residents must not be negative")
        if not (1 <= self.engine_port_base <= 65535):
            raise ConfigurationError("engine_port_base must be a valid TCP port")


class ModelManager:
    """A ``Component`` and a ``HealthProvider``. Owns enable, swap, drain and disable.

    Every public method holds one lock. The operations are multi-step and each step is
    ``await``-ing something slow — a filesystem, a budget, a runner — so without it two
    concurrent enables of the same digest would both pass the "not already resident" check,
    both reserve memory, and both load. The lock is coarse on purpose: model residency changes
    are rare, operator-driven, and worth serialising.
    """

    def __init__(
        self,
        registry: PluginRegistry,
        aliases: InMemoryAliasTable,
        residency: ResidencyMachine,
        memory: MemoryBudgetManager,
        runners: RunnerFactory,
        clock: Clock,
        metrics: MetricsSink,
        *,
        policy: ManagerPolicy | None = None,
        logger: Any | None = None,
    ) -> None:
        self._registry = registry
        self._aliases = aliases
        self._residency = residency
        self._memory = memory
        self._runners = runners
        self._clock = clock
        self._metrics = metrics
        self._policy = policy if policy is not None else ManagerPolicy()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._inflight = InflightTracker(metrics, clock)
        self._handles: dict[ModelDigest, RunnerHandle] = {}
        self._recoverable: set[ModelDigest] = set()
        self._pending_recover: set[ModelDigest] = set()
        self._lock = asyncio.Lock()
        self._started = False
        self._draining = False
        self._eviction_task: asyncio.Task[None] | None = None
        self._weight_lease_task: asyncio.Task[None] | None = None
        self._next_engine_port = int(self._policy.engine_port_base)

    @property
    def component_id(self) -> ComponentId:
        return MANAGER_ID

    @property
    def inflight(self) -> InflightTracker:
        """Exposed so the dispatcher can mark work in and out.

        The scheduler owns dispatch and the manager owns withdrawal, and drain is the point at
        which those two facts have to be the same number. Handing out the tracker rather than
        duplicating the count is what keeps them from disagreeing.
        """
        return self._inflight

    # -- lifecycle ---------------------------------------------------------------------

    async def start(self) -> None:
        """Scan the mount, then optionally promote configured bound aliases.

        Autoload never invents aliases: each name must already resolve in the alias table
        (operator/bring-up flip). Unknown aliases are logged and skipped.
        """
        if self._started:
            return
        report = await self._registry.scan()
        self._started = True
        if self._policy.eviction_enabled:
            self._eviction_task = asyncio.create_task(self._eviction_loop())
        if self._policy.weights_lease_renewal_enabled:
            self._weight_lease_task = asyncio.create_task(self._weight_lease_loop())
        self._log.info(
            "manager_started",
            component=COMPONENT,
            available=report.usable,
            rejected=len(report.rejections),
            weights_lease_renewal=self._policy.weights_lease_renewal_enabled,
        )
        for raw_alias in self._policy.autoload_aliases:
            alias = ModelAlias(raw_alias)
            outcome = await self.ensure_ready(alias)
            if isinstance(outcome, Err):
                self._log.warning(
                    "autoload_alias_skipped",
                    component=COMPONENT,
                    alias=raw_alias,
                    code=outcome.error.code,
                    failure=outcome.error.failure.value,
                )
            else:
                self._log.info("autoload_alias_ready", component=COMPONENT, alias=raw_alias)

    async def stop(self, deadline: Deadline) -> None:
        """Drain and disable everything resident, within the deadline.

        Best-effort by construction. Every stage has to be survivable if skipped, because the
        process is exiting either way — but draining first means a client gets its answer
        instead of a reset connection, and that is worth the attempt.
        """
        self._draining = True
        if self._eviction_task is not None:
            self._eviction_task.cancel()
            self._eviction_task = None
        if self._weight_lease_task is not None:
            self._weight_lease_task.cancel()
            self._weight_lease_task = None

        for record in self._residency.resident():
            if record.state is ResidencyState.READY:
                await self.drain(record.digest, deadline)
            await self.disable(record.digest)
        self._log.info(
            "manager_stopped", component=COMPONENT, resident=len(self._residency.resident())
        )

    # -- the model lifecycle -----------------------------------------------------------

    async def rescan_registry(self) -> DiscoveryReport:
        """Operator remount refresh: re-read plugins so a newly staged ``.minisig`` can
        flip ``signed=True`` under ``AcceptUnsigned`` without a full process restart.

        Does not enable, disable, or invent digests. Enable remains the load gate.
        """
        return await self._registry.scan()

    async def enable(self, digest: ModelDigest) -> Outcome[RunnerHandle, EnableError]:
        """Take a model from ``ABSENT`` to ``READY``, or refuse and leave nothing behind.

        Every failure path releases whatever it acquired before returning. That is the property
        worth checking in review: a partially-enabled model that still holds its reservation is
        memory the runtime believes is in use by something that will never serve.
        """
        async with self._lock:
            if self._draining:
                return self._refuse(digest, EnableFailure.SHUTTING_DOWN, "shutting_down")
            return await self._enable_locked(digest)

    async def ensure_ready(self, alias: ModelAlias) -> Outcome[RunnerHandle, EnableError]:
        """B2: request-path residency for a **bound** alias.

        * Alias unknown → ``UNKNOWN_DIGEST`` / ``unknown_alias`` (never remapped).
        * Digest already ``READY`` with a live handle → return it (no reload).
        * Digest ``ABSENT`` → ``_enable_locked`` (single-flight via ``self._lock``).
        * Other states (quarantined / failed / mid-load under lock) → refuse clearly.

        Does **not** invent aliases. Bring-up still flips aliases; this only promotes the
        digest an existing alias already names.
        """
        async with self._lock:
            if self._draining:
                return self._refuse(
                    ModelDigest(""), EnableFailure.SHUTTING_DOWN, "shutting_down"
                )
            resolved = await self._aliases.resolve(alias)
            if isinstance(resolved, Err):
                self._metrics.counter(PROMOTIONS, {"outcome": "unknown_alias"}).inc()
                self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "unknown_alias"}).inc()
                return self._refuse(
                    ModelDigest(""), EnableFailure.UNKNOWN_DIGEST, "unknown_alias"
                )
            digest = resolved.value
            record = self._residency.record(digest)
            if record.can_serve:
                handle = self._handles.get(digest)
                if handle is not None and handle.fence == record.generation:
                    self._metrics.counter(PROMOTIONS, {"outcome": "already_ready"}).inc()
                    self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "already_ready"}).inc()
                    return Ok(handle)
                self._metrics.counter(PROMOTIONS, {"outcome": "failed"}).inc()
                self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "failed"}).inc()
                return self._refuse(digest, EnableFailure.LOAD_FAILED, "handle_missing")

            if record.state is ResidencyState.QUARANTINED:
                self._metrics.counter(PROMOTIONS, {"outcome": "failed"}).inc()
                self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "failed"}).inc()
                return self._refuse(
                    digest, EnableFailure.QUARANTINED, quarantine_reason(record.findings)
                )

            if record.state is not ResidencyState.ABSENT:
                # Under the manager lock another enable cannot be mid-flight. Non-ABSENT
                # non-READY means FAILED/DRAINING/etc. — refuse rather than force.
                self._metrics.counter(PROMOTIONS, {"outcome": "failed"}).inc()
                self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "failed"}).inc()
                return self._refuse(digest, EnableFailure.ALREADY_RESIDENT, record.state.value)

            self._metrics.counter(PROMOTIONS, {"outcome": "requested"}).inc()
            self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "requested"}).inc()
            self._log.info(
                "residency_promotion_start",
                component=COMPONENT,
                alias=alias,
                digest=digest,
            )
            enabled = await self._enable_locked(digest)
            if isinstance(enabled, Err):
                self._metrics.counter(PROMOTIONS, {"outcome": "failed"}).inc()
                self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "failed"}).inc()
                self._log.warning(
                    "residency_promotion_failed",
                    component=COMPONENT,
                    alias=alias,
                    digest=digest,
                    code=enabled.error.code,
                    failure=enabled.error.failure.value,
                )
                return enabled
            self._metrics.counter(PROMOTIONS, {"outcome": "ready"}).inc()
            self._metrics.counter(MODEL_PROMOTIONS, {"outcome": "ready"}).inc()
            self._log.info(
                "residency_promotion_ready",
                component=COMPONENT,
                alias=alias,
                digest=digest,
            )
            return enabled

    async def note_engine_lost(self) -> tuple[ModelDigest, ...]:
        """Snapshot READY digests and force them ABSENT after engine LOST.

        Completions are failed by the composition root; this only resets residency so a
        later ``recover_residents`` can re-enable through the normal load path. Plugin
        registry clear (if any) happens outside — callers must re-scan before recover.

        Withdrawal always goes ``READY → DRAINING → ABSENT`` (no illegal READY→ABSENT).
        """
        async with self._lock:
            ready = tuple(
                record.digest
                for record in self._residency.records()
                if record.state is ResidencyState.READY
            )
            pending = set(ready) | set(self._recoverable)
            self._pending_recover = set(pending)
            for digest in pending:
                record = self._residency.record(digest)
                if record.state is ResidencyState.ABSENT:
                    self._handles.pop(digest, None)
                    self._inflight.reset(digest)
                    continue
                if record.state is ResidencyState.READY:
                    drained = self._residency.transition(
                        digest,
                        ResidencyState.DRAINING,
                        reason="engine_lost",
                        lease=record.lease,
                    )
                    if isinstance(drained, Err):
                        self._log.error(
                            "engine_lost_drain_refused",
                            component=COMPONENT,
                            digest=digest,
                            error=str(drained.error),
                        )
                        continue
                    record = drained.value
                await self._release(record)
                self._handles.pop(digest, None)
                self._inflight.reset(digest)
                self._recoverable.discard(digest)
                absent = self._residency.transition(
                    digest, ResidencyState.ABSENT, reason="engine_lost", lease=None
                )
                if isinstance(absent, Err):
                    # Mid-load states may need FAILED first.
                    self._residency.transition(
                        digest, ResidencyState.FAILED, reason="engine_lost", lease=None
                    )
                    self._residency.transition(
                        digest, ResidencyState.ABSENT, reason="engine_lost", lease=None
                    )
            self._log.warning(
                "engine_lost_residency_reset",
                component=COMPONENT,
                digests=len(self._pending_recover),
            )
            return tuple(sorted(self._pending_recover))

    async def recover_residents(self) -> dict[str, int]:
        """Re-enable digests recorded by ``note_engine_lost`` (B7).

        Does **not** resume interrupted inference requests. Unknown/missing registry
        entries are counted as failed and left for the operator.
        """
        if not self._policy.reload_on_engine_recover:
            self._log.info("recover_residents_skipped", component=COMPONENT, reason="flag_off")
            return {"skipped": 1, "ready": 0, "failed": 0}

        await self._registry.scan()
        digests = tuple(sorted(self._pending_recover))
        self._pending_recover.clear()
        ready = 0
        failed = 0
        for digest in digests:
            async with self._lock:
                outcome = await self._enable_locked(digest)
            if isinstance(outcome, Err):
                failed += 1
                self._metrics.counter(RECOVER_RELOADS, {"outcome": "failed"}).inc()
                self._log.error(
                    "recover_resident_failed",
                    component=COMPONENT,
                    digest=digest,
                    code=outcome.error.code,
                )
            else:
                ready += 1
                self._recoverable.add(digest)
                self._metrics.counter(RECOVER_RELOADS, {"outcome": "ready"}).inc()
                self._log.info("recover_resident_ready", component=COMPONENT, digest=digest)
        return {"skipped": 0, "ready": ready, "failed": failed}

    async def drain(self, digest: ModelDigest, deadline: Deadline) -> DrainReport:
        """Stop admitting, let in-flight work finish, report what did not.

        Not gated on the lock, and that is deliberate: a drain can legitimately take the whole
        deadline, and holding the manager lock for it would block every other model operation —
        including the enable of the replacement that the drain exists to make room for.
        """
        started_ns = self._clock.now_ns()
        record = self._residency.record(digest)
        if record.state is not ResidencyState.READY:
            return drain_report(digest, completed=0, abandoned=0, took=Millis(0))

        outcome = self._residency.transition(
            digest, ResidencyState.DRAINING, reason="operator_drain", lease=record.lease
        )
        if isinstance(outcome, Err):
            return drain_report(digest, completed=0, abandoned=0, took=Millis(0))

        outstanding = self._inflight.count(digest)
        quiet = await await_idle(self._inflight, digest, deadline, self._clock)
        abandoned = 0 if quiet else self._inflight.count(digest)
        took = Millis(max(0, (self._clock.now_ns() - started_ns) // 1_000_000))

        self._metrics.counter(DRAINS, {"clean": str(quiet).lower()}).inc()
        report = drain_report(
            digest, completed=outstanding - abandoned, abandoned=abandoned, took=took
        )
        if not report.clean:
            # Warning rather than info: abandoning in-flight work is a real consequence for a
            # real user, and it is the signal that the drain deadline is configured too tight.
            self._log.warning(
                "drain_incomplete",
                component=COMPONENT,
                digest=digest,
                abandoned=abandoned,
                took_ms=int(took),
            )
        return report

    async def disable(self, digest: ModelDigest) -> None:
        """Release the reservation and return the model to ``ABSENT``.

        **Phase 1 limitation, stated rather than hidden.** The runner is in-process, so this
        returns the bytes to the *ledger* but not to the device: a framework's caching allocator
        keeps pages it has been handed, and only ending the process actually gives them back
        (feasibility review B8). The ledger is what admission consults, so the accounting is
        correct — but a Phase 2 out-of-process runner must terminate the process here, and the
        warning below is what will make it obvious that it does not yet.
        """
        async with self._lock:
            record = self._residency.record(digest)
            if record.state is ResidencyState.ABSENT:
                return
            await self._release(record)
            self._handles.pop(digest, None)
            self._inflight.reset(digest)
            self._recoverable.discard(digest)
            transition = self._residency.transition(
                digest, ResidencyState.ABSENT, reason="disabled", lease=None
            )
            if isinstance(transition, Err):
                self._log.error(
                    "disable_refused",
                    component=COMPONENT,
                    digest=digest,
                    state=record.state.value,
                )
                return
            self._log.warning(
                "model_disabled_in_process",
                component=COMPONENT,
                digest=digest,
                # The honest caveat, on every disable, at a level that will be seen.
                note="ledger_released_device_memory_returns_on_process_exit",
            )

    async def swap(
        self, alias: ModelAlias, to: ModelDigest
    ) -> Outcome[RunnerHandle, EnableError | ConflictError]:
        """Promote a new version behind an alias. Health first, pointer second.

        This is the operation the alias indirection exists for, and the order is the entire
        value of it: the new model is enabled, loaded, reconciled and warm *before* the pointer
        moves, and the pointer moves in one compare-and-swap. A client sees the old digest or
        the new one, never a gap and never a model that has not proved itself.

        The previous version is deliberately left resident. Unloading it here would make
        rollback mean "load the old model again", which takes minutes; leaving it costs memory
        the operator can reclaim with an explicit disable once the new version has held up.
        """
        async with self._lock:
            current = self._residency.record(to)
            if current.can_serve:
                handle = self._handles.get(to)
                enabled: Outcome[RunnerHandle, EnableError] = (
                    Ok(handle)
                    if handle is not None
                    else self._refuse(to, EnableFailure.LOAD_FAILED, "handle_missing")
                )
            else:
                enabled = await self._enable_locked(to)
            if isinstance(enabled, Err):
                return enabled

            fence = self._aliases.fence(alias)
            flipped = await self._aliases.flip(alias, to, fence=fence)
            if isinstance(flipped, Err):
                # The new model stays resident and healthy. Nothing is rolled back, because
                # nothing was published: the alias still points where it did, and the operator
                # can retry the flip against the fence they now know about.
                self._log.warning(
                    "swap_conflict",
                    component=COMPONENT,
                    alias=alias,
                    presented_fence=fence,
                    actual_fence=flipped.error.actual_fence,
                )
                return flipped
            return enabled

    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, EnableError]:
        """Point an alias back one version, and refuse if that version cannot serve.

        The check is the point. A rollback to a model that has since been disabled or
        quarantined would replace a bad version with no version, which is a worse outage than
        the one being escaped.
        """
        async with self._lock:
            binding = self._aliases.binding(alias)
            if binding is None or binding.previous is None:
                return self._refuse(
                    ModelDigest(""), EnableFailure.UNKNOWN_DIGEST, "no_previous_version"
                )
            previous = binding.previous
            if not self._residency.record(previous).can_serve:
                return self._refuse(previous, EnableFailure.QUARANTINED, "previous_not_ready")
            restored = await self._aliases.rollback(alias)
            if isinstance(restored, Err):
                return self._refuse(previous, EnableFailure.UNKNOWN_DIGEST, "no_previous_version")
            return Ok(restored.value)

    async def resolve(self, alias: ModelAlias) -> RunnerHandle | None:
        """Alias to a serving handle. The routing path.

        Returns ``None`` for every reason a caller cannot distinguish anyway — unknown alias,
        model not resident, handle stale — because the router's response is identical in each
        case and a four-way discrimination here would be four branches that all produce the
        same 503.
        """
        digest = await self._aliases.resolve(alias)
        if isinstance(digest, Err):
            return None
        handle = self._handles.get(digest.value)
        if handle is None or not self._residency.record(digest.value).can_serve:
            return None
        if handle.fence != self._residency.record(digest.value).generation:
            # A handle from a previous residency generation. Refused rather than used: the
            # runner it names has been replaced, and its memory belongs to something else now.
            self._log.warning("stale_runner_handle", component=COMPONENT, digest=digest.value)
            return None
        return handle

    async def clear_quarantine(self, digest: ModelDigest) -> Outcome[None, EnableError]:
        """The only way out of quarantine, and it requires a human.

        Automatic recovery is the tempting version and the wrong one: a plugin that over-runs
        its declaration would cycle through quarantine indefinitely, and each pass would take
        memory from whichever tenant was unlucky enough to be admitted just before it.
        """
        async with self._lock:
            record = self._residency.record(digest)
            if record.state is not ResidencyState.QUARANTINED:
                return self._refuse(digest, EnableFailure.UNKNOWN_DIGEST, "not_quarantined")
            transition = self._residency.transition(
                digest, ResidencyState.ABSENT, reason="quarantine_cleared", lease=None
            )
            if isinstance(transition, Err):
                return self._refuse(digest, EnableFailure.QUARANTINED, transition.error.code)
            self._log.warning("quarantine_cleared", component=COMPONENT, digest=digest)
            return Ok(None)

    def handle_for(self, digest: ModelDigest) -> RunnerHandle | None:
        """The serving handle for a digest, or ``None``.

        Public because the router needs it and was reaching into ``_handles`` to get it. A
        private attribute read from another module is a coupling with no contract: nothing
        stops the dictionary changing shape, and nothing says what a missing key means.
        """
        return self._handles.get(digest)

    def state(self, digest: ModelDigest) -> ResidencyState:
        return self._residency.state(digest)

    def records(self) -> tuple[Record, ...]:
        return self._residency.records()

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
            return probes.failing(self._clock, probes.STOPPED)

        serving = [record for record in self._residency.records() if record.can_serve]
        if not serving:
            # Not ready rather than failing. A node with no model enabled is a normal state
            # during a rollout, and reporting it as a failure would restart a healthy process.
            return probes.failing(self._clock, probes.NOT_READY, models=0)
        quarantined = sum(
            1 for record in self._residency.records() if record.state is ResidencyState.QUARANTINED
        )
        if quarantined:
            return probes.degraded(
                self._clock, "models_quarantined", serving=len(serving), quarantined=quarantined
            )
        return probes.ok(self._clock, probes.READY, serving=len(serving))

    async def _eviction_loop(self) -> None:
        """Age out `WARM` and `COLD` residents. Started only when the policy enables it.

        **Opportunistic, never queued.** If an operator action holds the lock, this tick is
        skipped rather than waiting behind it. Eviction is the one residency change nobody
        asked for, so it is the one that should yield: a swap that waits four seconds because a
        background timer got to the lock first is a real latency regression caused by a
        housekeeping task, and the next tick is five seconds away regardless.

        Every failure is caught and logged rather than raised. A loop that dies takes idle
        eviction with it silently, and the memory it would have reclaimed is not reclaimed by
        anything else.
        """
        while True:
            try:
                await self._clock.sleep(self._policy.eviction_tick_ms)
                if self._draining:
                    break
                if self._lock.locked():
                    continue

                now = self._clock.now_ns()
                evict_candidates: list[ModelDigest] = []

                for record in self._residency.records():
                    if not record.holds_memory:
                        continue

                    entry = self._registry.entry(record.digest)
                    if entry is None:
                        continue

                    if ResidencyPolicy.should_evict(
                        tier=entry.manifest.policy.tier,
                        idle_timeout_s=int(entry.manifest.policy.idle_timeout_s),
                        inflight_count=self._inflight.count(record.digest),
                        last_idle_ns=self._inflight.last_idle_ns(record.digest),
                        since_ns=record.since_ns,
                        now_ns=now,
                        minimum_residency=bool(entry.manifest.policy.minimum_residency),
                    ):
                        evict_candidates.append(record.digest)

                for digest in evict_candidates:
                    grace = Deadline.after(self._clock, self._policy.evict_drain_grace)
                    await self.drain(digest, grace)
                    await self.disable(digest)
                    self._metrics.counter(MODEL_EVICTIONS, {"reason": "idle_timeout"}).inc()
                    self._log.info("model_evicted", component=COMPONENT, digest=str(digest))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._log.error("eviction_loop_error", component=COMPONENT, error=str(exc))

    async def _weight_lease_loop(self) -> None:
        """Renew WEIGHTS leases for residents that still hold memory.

        The lease TTL is the only bound on a crashed mid-load reservation. Without this
        tick, a healthy READY model loses its engine lease to the sweeper after
        ``weights_lease_ttl`` and ``weights_committed_bytes`` silently drops to 0 while
        GPU residency continues — the stress-validation gap.

        Same lock-yield rule as eviction: if an operator action holds the lock, skip the
        tick rather than queue behind it.
        """
        # Renew well inside the TTL. Cap by eviction_tick so we don't spin denser than
        # other housekeeping; floor at 1s so a misconfigured 1ms tick cannot DOS renew.
        tick = Millis(
            max(
                1_000,
                min(int(self._policy.eviction_tick_ms), int(self._policy.weights_lease_ttl) // 3),
            )
        )
        while True:
            try:
                await self._clock.sleep(tick)
                if self._draining:
                    break
                if self._lock.locked():
                    continue
                await self._renew_weight_leases()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._log.error("weight_lease_loop_error", component=COMPONENT, error=str(exc))

    async def _renew_weight_leases(self) -> None:
        """Renew or rebind every resident WEIGHTS lease; warn on ledger/residency drift."""
        for record in self._residency.resident():
            if record.lease is None:
                self._metrics.counter(WEIGHT_ACCOUNTING_DIVERGENCE, {"reason": "missing_lease"}).inc()
                self._log.warning(
                    "weight_accounting_divergence",
                    component=COMPONENT,
                    digest=str(record.digest),
                    state=record.state.value,
                    detail="resident_holds_memory_without_lease",
                )
                continue
            renewed = await self._memory.renew(record.lease)
            if isinstance(renewed, Ok):
                self._metrics.counter(WEIGHT_LEASE_RENEWS, {"result": "ok"}).inc()
                continue
            reason = renewed.error.reason
            self._metrics.counter(
                WEIGHT_LEASE_RENEWS, {"result": reason.value if hasattr(reason, "value") else str(reason)}
            ).inc()
            self._metrics.counter(
                WEIGHT_ACCOUNTING_DIVERGENCE, {"reason": "renew_failed"}
            ).inc()
            self._log.warning(
                "weight_accounting_divergence",
                component=COMPONENT,
                digest=str(record.digest),
                state=record.state.value,
                lease=str(record.lease),
                denial=reason.value if hasattr(reason, "value") else str(reason),
                detail="ledger_lease_missing_while_resident_ready",
            )
            if reason in {DenialReason.UNKNOWN_LEASE, DenialReason.LEASE_EXPIRED}:
                await self._rebind_weight_lease(record.digest)

    async def _rebind_weight_lease(self, digest: ModelDigest) -> None:
        """Best-effort: re-reserve + commit declared weight bytes and attach the new lease."""
        entry = self._registry.entry(digest)
        if entry is None:
            return
        record = self._residency.record(digest)
        if not record.holds_memory or record.state is not ResidencyState.READY:
            return
        requested = Bytes(entry.manifest.weight_bytes + PROCESS_FLOOR_BYTES)
        reserved = await self._memory.try_reserve(
            ReservationRequest(
                tenant=_WEIGHTS_TENANT,
                pool=PoolId.WEIGHTS,
                requested=requested,
                workload=WorkloadClass.MAINTENANCE,
                ttl=self._policy.weights_lease_ttl,
            )
        )
        if isinstance(reserved, Err):
            self._log.error(
                "weight_lease_rebind_denied",
                component=COMPONENT,
                digest=str(digest),
                denial=reserved.error.reason.value,
            )
            return
        lease = reserved.value
        # Commit declared weights (not reserve+floor): matches the initial load settle path
        # where actual_bytes ≈ weight_bytes and the floor was headroom, not charged residency.
        actual = Bytes(entry.manifest.weight_bytes)
        committed = await self._memory.commit(lease.lease, actual)
        if isinstance(committed, Err):
            await self._memory.release(lease.lease, zeroize=True)
            self._log.error(
                "weight_lease_rebind_commit_failed",
                component=COMPONENT,
                digest=str(digest),
                quarantine=committed.error.reason.value,
            )
            return
        rebound = self._residency.rebind_lease(digest, lease.lease, reason="weight_lease_rebound")
        if isinstance(rebound, Err):
            await self._memory.release(lease.lease, zeroize=True)
            return
        self._metrics.counter(WEIGHT_LEASE_REBINDS, {}).inc()
        self._log.warning(
            "weight_lease_rebound_ok",
            component=COMPONENT,
            digest=str(digest),
            lease=str(lease.lease),
            bytes=int(actual),
        )

    # -- internals ---------------------------------------------------------------------

    def _allocate_engine_port(self) -> int:
        """Monotonic loopback port for the next non-null runner argv.

        Held under ``_enable_locked``'s lock; not free-threaded. Ports are not recycled on
        disable — 64k is enough for a process lifetime of operator enables.
        """
        port = self._next_engine_port
        if port > 65535:
            raise ConfigurationError("engine port allocator exhausted")
        self._next_engine_port = port + 1
        return port

    async def _enable_locked(  # noqa: PLR0911 — each return is a refusal with its own cause
        self, digest: ModelDigest
    ) -> Outcome[RunnerHandle, EnableError]:
        """The five stages, in order, each free to abandon what the previous one acquired.

        Written as four calls rather than one long body because the stage boundaries *are* the
        rollback boundaries: `_reserve` owns the lease until `_publish` accepts it, and every
        early return in between releases it. Flattening them would make that ownership implicit.

        The return count is the count of distinct refusals, which is the thing an operator reads
        off the `code` field. Collapsing two of them to satisfy the linter would merge two causes
        into one message — the exact conflation that made a missing artefact report itself as an
        invalid manifest.
        """
        entry = self._admit(digest)
        if isinstance(entry, Err) and entry.error.failure is EnableFailure.CAPACITY_EXCEEDED:
            await self._pressure_evict_for_slot(digest)
            entry = self._admit(digest)
        if isinstance(entry, Err):
            return entry

        manifest = entry.value.manifest
        # Registry locator is the plugin directory (holds model.yaml). Engines that take
        # ``-m`` need the GGUF file — see ``resolve_model_artefact``. Null runners ignore
        # the path; keep the directory so argv resolution stays a no-op tuple.
        model_path = entry.value.locator
        port: int | None = None
        mmproj_path: str | None = None
        if manifest.runtime.runner is not RunnerKind.NULL:
            try:
                model_path = resolve_model_artefact(entry.value.locator)
            except ConfigurationError:
                # Reported separately from argv resolution because the operator's next move
                # differs: the manifest is *valid* and the weights are simply not staged, and
                # `argv_resolution_failed` sent them to re-read a document with nothing wrong
                # with it. `EnableFailure` has no artefact member, so the failure class is still
                # INVALID_MANIFEST — widening that enum is the better fix and belongs to the
                # `interfaces` owner, not to this call site.
                return self._refuse(digest, EnableFailure.INVALID_MANIFEST, "artefact_missing")
            if manifest.runtime.mmproj is not None:
                try:
                    mmproj_path = resolve_mmproj_artefact(
                        entry.value.locator, manifest.runtime.mmproj
                    )
                except ConfigurationError:
                    return self._refuse(digest, EnableFailure.INVALID_MANIFEST, "mmproj_missing")
            # Allocated only once the artefact is known to exist, so a doomed enable does not
            # consume a port number that the next one then skips.
            port = self._allocate_engine_port()
        try:
            engine_args = resolve_engine_argv(
                manifest.runtime.runner,
                model_path,
                max_context_per_session=int(manifest.policy.max_context_per_session),
                max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
                # Explicit rather than a `**kwargs` splat. A `dict[str, int]` cannot be proven
                # to carry only `port`, so mypy matched it against `host: str` — and at runtime
                # such a dict could legally have supplied `host=8080`.
                port=port,
                mmproj_path=mmproj_path,
                served_name=manifest.runtime.served_name,
                disable_thinking=bool(manifest.runtime.disable_thinking),
            )
        except ConfigurationError:
            return self._refuse(digest, EnableFailure.INVALID_MANIFEST, "argv_resolution_failed")

        # The union of both sources, and the union is the point. `manifest.policy` is the
        # per-model prohibition — its own docstring says "Enforced at load" — and reading only
        # `self._policy` left that field decorative: a manifest could forbid a flag, the
        # resolver could emit it, and the load would proceed. It went unnoticed because the one
        # manifest fixture forbids `--swa-full`, which the manager's global default also names,
        # so the two lists happened to agree and the gate looked like it worked.
        #
        # Global flags are a floor that applies to every model; manifest flags are that model's
        # own additions. Neither can weaken the other, so the check is over both.
        for flag in (*self._policy.forbidden_flags, *manifest.policy.forbidden_flags):
            if flag in engine_args:
                return self._refuse(
                    digest,
                    EnableFailure.INVALID_MANIFEST,
                    f"forbidden_flag_{flag.lstrip('-')}",
                )

        reservation = await self._reserve(digest, manifest)
        if isinstance(reservation, Err) and reservation.error.failure is EnableFailure.NO_MEMORY:
            needed = Bytes(int(manifest.weight_bytes) + PROCESS_FLOOR_BYTES)
            await self._pressure_evict_for_weight(needed, exclude=digest)
            # Failed reserve returned the digest to ABSENT; re-admit then retry once.
            re_admitted = self._admit(digest)
            if isinstance(re_admitted, Err):
                return re_admitted
            reservation = await self._reserve(digest, manifest)
        if isinstance(reservation, Err):
            return reservation

        loaded = await self._load(digest, manifest, reservation.value, engine_args)
        if isinstance(loaded, Err):
            return loaded
        runner, result = loaded.value
        return await self._publish(digest, manifest, reservation.value, runner, result)

    def _admit(self, digest: ModelDigest) -> Outcome[RegistryEntry, EnableError]:
        """Stage 1. Nothing is acquired here, so every refusal is free."""
        record = self._residency.record(digest)
        if record.state is ResidencyState.QUARANTINED:
            return self._refuse(
                digest, EnableFailure.QUARANTINED, quarantine_reason(record.findings)
            )
        if record.state is not ResidencyState.ABSENT:
            return self._refuse(digest, EnableFailure.ALREADY_RESIDENT, record.state.value)

        entry = self._registry.entry(digest)
        if entry is None:
            return self._refuse(digest, EnableFailure.UNKNOWN_DIGEST, "not_in_catalog")
        if not entry.signed:
            # The catalog can hold an unsigned artifact — discovery reports what is on the
            # mount — but nothing unsigned is ever loaded. Reporting it and refusing it are
            # different jobs, and this is the one that matters.
            return self._refuse(digest, EnableFailure.UNSIGNED, "unsigned")

        active_llms, active_non_llms = self._resident_counts()
        admitted = ResidencyPolicy.can_admit(
            entry.manifest,
            active_llms=active_llms,
            max_llms=self._policy.max_llm_residents,
            active_non_llms=active_non_llms,
            max_non_llms=self._policy.max_non_llm_residents,
        )
        if isinstance(admitted, Err):
            return self._refuse(digest, EnableFailure.CAPACITY_EXCEEDED, admitted.error)

        self._residency.transition(digest, ResidencyState.VALIDATING, reason="validating")
        return Ok(entry)

    async def _warmup(
        self, digest: ModelDigest, manifest: ModelManifest, runner: ModelRunner
    ) -> None:
        """Ask the runner to warm itself. Closes `health.warmup_prompts`.

        **The manager does not know how to warm a model, and must not.** The first version of
        this method built an ``ExecuteKind.GENERATE`` request for every model — protocol-specific
        knowledge in a generic component, which was invisible while one kind existed and would
        have sent a generate request to an embedding engine the moment one did. Warming belongs
        to the transport, which owns the protocol: a generating engine warms by generating, an
        embedding engine by encoding.

        Still called from here, and still before `READY`, because *whether* to warm and *how
        many* are policy the manifest states and the manager enforces. Only the *how* moved.

        Fail-soft. A model that loaded, reconciled and passed every gate is serviceable; a
        warm-up that errored is a lost optimisation, not grounds to refuse a model the operator
        asked for. Logged rather than swallowed, so a runner that cannot warm is visible instead
        of merely slow.
        """
        prompts = int(manifest.health.warmup_prompts)
        if prompts <= 0:
            return
        try:
            await runner.warmup(prompts)
        except Exception as exc:
            self._log.warning(
                "warmup_failed",
                component=COMPONENT,
                digest=str(digest),
                requested=prompts,
                error=str(exc),
            )
            return
        self._log.info("model_warmed", component=COMPONENT, digest=str(digest), prompts=prompts)

    def _resident_counts(self) -> tuple[int, int]:
        """``(llm_residents, non_llm_residents)`` among models currently holding memory.

        Counted from the registry rather than cached, because a cache of this would have to be
        invalidated on every quarantine, eviction and failed load — four places that can each
        forget. It is a walk over a handful of records on an operator-paced path.

        A record whose registry entry has vanished is counted as neither. It holds memory the
        budget knows about, but nothing here can classify it, and guessing a class in order to
        enforce a cap is how a cap comes to refuse the wrong model.
        """
        llms = 0
        non_llms = 0
        for record in self._residency.records():
            if not record.holds_memory:
                continue
            entry = self._registry.entry(record.digest)
            if entry is None:
                continue
            if is_llm_resident(entry.manifest):
                llms += 1
            else:
                non_llms += 1
        return llms, non_llms

    def residency_resource_views(self) -> tuple[dict[str, object], ...]:
        """Operator-facing residency rows for status (eviction eligibility, weight claim)."""
        now = self._clock.now_ns()
        views: list[dict[str, object]] = []
        for record in self._residency.records():
            entry = self._registry.entry(record.digest)
            inflight = self._inflight.count(record.digest)
            tier = entry.manifest.policy.tier if entry is not None else None
            minimum = (
                bool(entry.manifest.policy.minimum_residency) if entry is not None else False
            )
            blocked = None
            if entry is not None:
                blocked = ResidencyPolicy.eviction_blocked_reason(
                    tier=entry.manifest.policy.tier,
                    state=record.state,
                    inflight_count=inflight,
                    minimum_residency=minimum,
                )
            weight = (
                int(entry.manifest.weight_bytes) + PROCESS_FLOOR_BYTES
                if entry is not None
                else None
            )
            last_idle = self._inflight.last_idle_ns(record.digest)
            idle_start = last_idle if last_idle is not None else record.since_ns
            views.append(
                {
                    "digest": str(record.digest),
                    "state": record.state.value,
                    "tier": tier.value if tier is not None else None,
                    "residency_class": (
                        entry.manifest.policy.residency_class.value if entry is not None else None
                    ),
                    "weight_bytes_with_floor": weight,
                    "inflight": inflight,
                    "idle_for_ns": max(0, int(now) - int(idle_start)),
                    "eviction_priority": (
                        int(entry.manifest.policy.eviction_priority) if entry is not None else None
                    ),
                    "load_priority": (
                        int(entry.manifest.policy.load_priority) if entry is not None else None
                    ),
                    "minimum_residency": minimum,
                    "eviction_eligible": blocked is None and record.state is ResidencyState.READY,
                    "eviction_blocked_reason": blocked,
                    "why_loaded": record.reason,
                }
            )
        return tuple(views)

    def _eviction_candidates(
        self, *, exclude: ModelDigest
    ) -> tuple[EvictionCandidate, ...]:
        now = self._clock.now_ns()
        out: list[EvictionCandidate] = []
        for record in self._residency.records():
            if record.digest == exclude or not record.holds_memory:
                continue
            entry = self._registry.entry(record.digest)
            if entry is None:
                continue
            pol = entry.manifest.policy
            inflight = self._inflight.count(record.digest)
            if inflight > 0:
                self._metrics.counter(
                    MODEL_EVICTION_BLOCKED_INFLIGHT, {"digest": str(record.digest)[:24]}
                ).inc()
            last_idle = self._inflight.last_idle_ns(record.digest)
            idle_start = last_idle if last_idle is not None else record.since_ns
            out.append(
                EvictionCandidate(
                    digest=record.digest,
                    tier=pol.tier,
                    state=record.state,
                    weight_bytes=Bytes(int(entry.manifest.weight_bytes) + PROCESS_FLOOR_BYTES),
                    inflight_count=inflight,
                    idle_duration_ns=Nanos(max(0, int(now) - int(idle_start))),
                    eviction_priority=int(pol.eviction_priority),
                    minimum_residency=bool(pol.minimum_residency),
                )
            )
        return tuple(out)

    async def _disable_unlocked(self, digest: ModelDigest, *, reason: str) -> bool:
        """Release a resident while the manager lock is already held (pressure eviction)."""
        record = self._residency.record(digest)
        if record.state is ResidencyState.ABSENT:
            return False
        if record.state is ResidencyState.READY:
            drained = self._residency.transition(
                digest, ResidencyState.DRAINING, reason=reason, lease=record.lease
            )
            if isinstance(drained, Err):
                return False
            record = drained.value
        await self._release(record)
        self._handles.pop(digest, None)
        self._inflight.reset(digest)
        self._recoverable.discard(digest)
        absent = self._residency.transition(
            digest, ResidencyState.ABSENT, reason=reason, lease=None
        )
        if isinstance(absent, Err):
            self._residency.transition(
                digest, ResidencyState.FAILED, reason=reason, lease=None
            )
            self._residency.transition(
                digest, ResidencyState.ABSENT, reason=reason, lease=None
            )
        self._metrics.counter(MODEL_EVICTIONS, {"reason": reason}).inc()
        self._log.info(
            "model_pressure_evicted",
            component=COMPONENT,
            digest=str(digest),
            reason=reason,
        )
        return True

    async def _pressure_evict_for_weight(
        self, needed: Bytes, *, exclude: ModelDigest
    ) -> tuple[ModelDigest, ...]:
        """Evict idle eligible WARM/COLD residents until ``needed`` weight bytes are free."""
        victims = ResidencyPolicy.pick_pressure_victims(
            self._eviction_candidates(exclude=exclude),
            needed_bytes=needed,
        )
        freed: list[ModelDigest] = []
        for digest in victims:
            if await self._disable_unlocked(digest, reason="pressure_weight"):
                freed.append(digest)
        return tuple(freed)

    async def _pressure_evict_for_slot(self, incoming: ModelDigest) -> tuple[ModelDigest, ...]:
        """Free one residency slot of the same class as ``incoming`` when possible."""
        entry = self._registry.entry(incoming)
        if entry is None:
            return ()
        want_llm = is_llm_resident(entry.manifest)
        filtered: list[EvictionCandidate] = []
        for cand in self._eviction_candidates(exclude=incoming):
            other = self._registry.entry(cand.digest)
            if other is None:
                continue
            if is_llm_resident(other.manifest) is want_llm:
                filtered.append(cand)
        victims = ResidencyPolicy.pick_pressure_victims(
            tuple(filtered),
            needed_bytes=Bytes(1),
        )
        freed: list[ModelDigest] = []
        for digest in victims[:1]:
            if await self._disable_unlocked(digest, reason="pressure_slot"):
                freed.append(digest)
        return tuple(freed)

    async def _reserve(
        self, digest: ModelDigest, manifest: ModelManifest
    ) -> Outcome[Reservation, EnableError]:
        """Stage 2. Declared bytes, before a runner process exists to hold undeclared ones."""
        reservation = await self._memory.try_reserve(
            ReservationRequest(
                tenant=_WEIGHTS_TENANT,
                pool=PoolId.WEIGHTS,
                requested=Bytes(manifest.weight_bytes + PROCESS_FLOOR_BYTES),
                workload=WorkloadClass.MAINTENANCE,
                ttl=self._policy.weights_lease_ttl,
            )
        )
        if isinstance(reservation, Err):
            self._residency.transition(
                digest, ResidencyState.ABSENT, reason=reservation.error.reason.value, lease=None
            )
            return self._refuse(digest, EnableFailure.NO_MEMORY, reservation.error.reason.value)

        lease = reservation.value
        self._residency.transition(
            digest, ResidencyState.RESERVED, reason="reserved", lease=lease.lease
        )
        return Ok(lease)

    async def _load(
        self,
        digest: ModelDigest,
        manifest: ModelManifest,
        lease: Reservation,
        engine_args: tuple[str, ...],
    ) -> Outcome[tuple[ModelRunner, LoadResult], EnableError]:
        """Stage 3. The reservation is live from here, so the failure path must release it."""
        self._residency.transition(
            digest, ResidencyState.LOADING, reason="loading", lease=lease.lease
        )
        started_ns = self._clock.now_ns()
        runner = await self._runners(digest)
        loaded = await runner.load(
            LoadProfile(
                digest=digest,
                max_context_tokens=manifest.max_context_tokens,
                kv_pool_bytes=self._policy.kv_pool_bytes,
                lease=lease.lease,
                fence=lease.fence,
                engine_args=engine_args,
                # The manifest projection an out-of-process runner cannot obtain for itself.
                # Resolved here, once, on the side that owns the manifest — the same reason
                # `engine_args` is resolved here rather than assembled in the runner.
                runner_kind=manifest.runtime.runner.value,
                modalities=tuple(manifest.capabilities.modalities),
                kv_bytes_per_token=manifest.kv_bytes_per_token,
                kv_seq_const_bytes=manifest.kv_seq_const_bytes,
            )
        )
        if isinstance(loaded, Err):
            await self._memory.release(lease.lease, zeroize=True)
            self._residency.transition(
                digest, ResidencyState.FAILED, reason=loaded.error.failure.value, lease=None
            )
            return self._refuse(digest, EnableFailure.LOAD_FAILED, loaded.error.code)

        self._emit_o2_load(digest, loaded.value, (self._clock.now_ns() - started_ns) / 1e9)
        return Ok((runner, loaded.value))

    async def _publish(
        self,
        digest: ModelDigest,
        manifest: ModelManifest,
        lease: Reservation,
        runner: ModelRunner,
        loaded: LoadResult,
    ) -> Outcome[RunnerHandle, EnableError]:
        """Stages 4 and 5: reconcile, then hand out a handle. The last chance to refuse."""
        self._residency.transition(
            digest, ResidencyState.WARMING, reason="reconciling", lease=lease.lease
        )
        findings = self._check(digest, manifest, loaded)
        # The actual figure is committed either way. The ledger must track reality, not
        # permission: refusing to record an over-run would leave every later admission decision
        # wrong in the same direction as the one that caused this.
        committed = await self._memory.commit(lease.lease, loaded.actual_bytes)
        if isinstance(committed, Err):
            # Fail closed: READY with an uncommitted / unknown lease is the accounting gap
            # that presented as weights_committed_bytes=0 under stress.
            await self._memory.release(lease.lease, zeroize=True)
            self._residency.transition(
                digest,
                ResidencyState.QUARANTINED,
                reason=committed.error.reason.value,
                lease=None,
            )
            return self._refuse(
                digest, EnableFailure.QUARANTINED, committed.error.reason.value
            )

        if findings:
            await self._memory.release(lease.lease, zeroize=True)
            self._residency.transition(
                digest,
                ResidencyState.QUARANTINED,
                reason=quarantine_reason(findings),
                lease=None,
                findings=findings,
            )
            return self._refuse(digest, EnableFailure.QUARANTINED, quarantine_reason(findings))

        await self._warmup(digest, manifest, runner)

        ready = self._residency.transition(
            digest, ResidencyState.READY, reason="ready", lease=lease.lease
        )
        if isinstance(ready, Err):
            await self._memory.release(lease.lease, zeroize=True)
            return self._refuse(digest, EnableFailure.LOAD_FAILED, ready.error.code)

        handle = RunnerHandle(
            digest=digest,
            runner=runner,
            fence=ready.value.generation,
            max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
        )
        self._handles[digest] = handle
        self._recoverable.add(digest)
        self._metrics.counter(ENABLES, {"outcome": "ready"}).inc()
        self._log.info(
            "model_ready",
            component=COMPONENT,
            digest=digest,
            generation=ready.value.generation,
            declared=int(manifest.weight_bytes),
            actual=int(loaded.actual_bytes),
            load_ms=int(loaded.load_ms),
        )
        return Ok(handle)

    def _check(
        self, digest: ModelDigest, manifest: ModelManifest, loaded: LoadResult
    ) -> tuple[Finding, ...]:
        """Reconcile, and return only the findings that make the model ineligible.

        The digest check comes first and short-circuits. If the runner loaded a different
        artifact, every other comparison is being made against the wrong document, and
        reporting five disagreements would obscure the one that explains them.
        """
        mismatch = digest_disagreement(digest, loaded.description)
        if mismatch is not None:
            return (mismatch.finding,)
        result = reconcile(
            manifest, loaded.description, loaded.actual_bytes, self._policy.reconcile
        )
        if not result.clean:
            self._log.warning(
                "reconciliation_findings",
                component=COMPONENT,
                digest=digest,
                ratio=round(result.ratio, 4),
                findings=[item.finding.value for item in result.disagreements],
                fields=[item.field for item in result.disagreements],
            )
        return tuple(item.finding for item in result.disagreements if item.finding.quarantines)

    async def _release(self, record: Record) -> None:
        if record.lease is None:
            return
        # `zeroize=True` unconditionally for weights. Weights are not tenant content, so
        # nothing private is at stake — but the flag's meaning is "wipe before reuse", and a
        # caller that declines it for convenience teaches the next caller that it is optional.
        await self._memory.release(record.lease, zeroize=True)

    def _refuse(self, digest: ModelDigest, failure: EnableFailure, code: str) -> Err[EnableError]:
        self._metrics.counter(ENABLES, {"outcome": failure.value}).inc()
        self._log.warning(
            "enable_refused",
            component=COMPONENT,
            digest=digest,
            failure=failure.value,
            code=code,
        )
        return Err(EnableError(failure=failure, code=code))

    def _emit_o2_load(self, digest: ModelDigest, loaded: LoadResult, load_seconds: float) -> None:
        """Arch Rev O2: load duration, weight bytes by digest, KV occupancy at load time.

        Generic for every kind — the third kind's gate must not teach the manager about OCR.
        ``digest`` is the residency label (not forbidden ``model_digest``). KV occupancy is
        read only through the budget's optional ``snapshot`` observability surface; absence of
        that method (a Protocol-only fake) reports zero rather than inventing a second ledger.
        """
        labels = {"digest": str(digest)}
        self._metrics.histogram(LOAD_SECONDS, labels, _LOAD_BUCKETS).observe(load_seconds)
        self._metrics.gauge(WEIGHT_BYTES, labels).set(int(loaded.actual_bytes))
        self._metrics.gauge(KV_OCCUPANCY_AT_LOAD, labels).set(self._kv_occupancy_bytes())

    def _kv_occupancy_bytes(self) -> float:
        snap_fn = getattr(self._memory, "snapshot", None)
        if not callable(snap_fn):
            return 0.0
        snap = snap_fn()
        pools = getattr(snap, "pools", None)
        if not isinstance(pools, dict):
            return 0.0
        usage = pools.get(PoolId.KV)
        if usage is None:
            return 0.0
        outstanding = getattr(usage, "outstanding", 0)
        return float(int(outstanding))


_WEIGHTS_TENANT: Final = TenantId("spark.system")
"""Weights are charged to the runtime, never to a tenant.

The tenant field on a reservation is the fairness and quota key, and weights are shared
infrastructure: billing them to whichever desktop happened to trigger the load would count one
tenant's quota against a resource every tenant is about to use — and would deny the second
desktop the very model they both asked for."""
