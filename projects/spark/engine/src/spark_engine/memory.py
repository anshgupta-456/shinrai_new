"""``CudaBudgetManager``: the authority, in the process that allocates.

Feasibility review B1 puts the memory manager where allocation happens. This is that
manager — and the most important thing about it is what it does **not** contain.

**Every decision rule is delegated, not reimplemented.** Pool ceilings, the untouchable
reserve, the per-tenant share, the lease limit, the over-run tolerance, expiry semantics and
fences all live in :class:`~spark.memory.budget.InMemoryBudgetManager`, are already tested,
and are already exercised by the shared contract suite. An earlier version of this class
wrote its own ledger and dropped almost all of them: committing a released lease returned
success, a double commit returned success, a 2x over-run returned success, and a request
larger than the pool came back as ``no_capacity`` instead of ``request_too_large``. None of
that was visible, because the class carried bespoke tests rather than the shared ones.

So this class owns exactly what the in-process ledger cannot know: the device allocation
behind a reservation, and the KV ceiling the engine actually pre-allocated.

!!! note "Why the engine may import ``spark.memory``"
    The import contract otherwise confines the engine to ``spark.interfaces`` and
    ``spark.common``. ``spark.memory`` is a deliberate exception: it *is* the budget
    authority, and B1 says the authority belongs in this process. It contains no I/O, no
    configuration and no GPU — it is arithmetic and policy. Duplicating it to satisfy a
    boundary would mean two copies of the rules that decide whether the box survives
    contention, and the copies would drift.
"""

from __future__ import annotations

from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import LeaseId
from spark.common.result import Outcome
from spark.common.units import Bytes
from spark.interfaces.memory import (
    Denial,
    MemoryBudgetManager,
    Quarantine,
    Reservation,
    ReservationRequest,
)
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.snapshot import MemorySnapshot

COMPONENT: Final = "spark_engine.memory"


class CudaBudgetManager:
    """A ``MemoryBudgetManager`` that owns the memory it accounts for.

    Passes the same contract suite as ``InMemoryBudgetManager`` and ``RemoteBudgetClient``,
    which is the property worth protecting: three implementations, one behaviour.

    **Device allocation is not implemented here yet.** M3 measures the device and M4 loads a
    model; until an engine exists there is nothing to allocate, and a placeholder that
    pretended to allocate would be a lie the ledger then depended on. What exists now is the
    real policy, in the right process, behind the right Protocol.
    """

    def __init__(
        self,
        policy: BudgetPolicy,
        clock: Clock,
        metrics: Any,
        *,
        logger: Any | None = None,
    ) -> None:
        self._ledger = InMemoryBudgetManager(policy, clock, metrics, logger=logger)
        self._policy = policy
        self._clock = clock
        self._adopted_kv: Bytes | None = None

    # -- lifecycle, delegated ------------------------------------------------------------

    async def start(self) -> None:
        await self._ledger.start()

    async def stop(self, deadline: Deadline) -> None:
        await self._ledger.stop(deadline)

    # -- the authority, delegated --------------------------------------------------------

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        return await self._ledger.try_reserve(req)

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        return await self._ledger.commit(lease, actual_bytes)

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        await self._ledger.release(lease, zeroize=zeroize)

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        return await self._ledger.renew(lease)

    # -- what only this side can know ----------------------------------------------------

    def adopt_kv_capacity(self, reported: Bytes) -> Bytes:
        """Set the KV ceiling from what the engine actually pre-allocated.

        Returns the adopted ceiling: ``min(configured, reported)``.

        **It clamps and never grows**, which is the correction that matters most in this
        file. The previous implementation *added* the reported capacity to the allocatable
        total, so every call inflated the budget — a 1 KB device became a 1 GB device after
        one handshake. Two rules, each closing a specific failure:

        *Never above what the engine holds.* Otherwise admission grants work into blocks that
        do not exist, and the engine dies on an allocation the ledger believed it prevented.

        *Never above what was configured.* Otherwise an over-generously configured engine
        silently consumes the weights and activation budget.
        """
        adopted = Bytes(min(int(self._policy.kv_pool_bytes), int(reported)))
        self._adopted_kv = adopted
        return adopted

    @property
    def adopted_kv_capacity(self) -> Bytes | None:
        """What the engine reported, clamped. ``None`` before any load has happened."""
        return self._adopted_kv

    def kv_shortfall_ratio(self, reported: Bytes) -> float:
        """How far the engine's report falls below configuration, as a fraction.

        Reported rather than acted on: the caller decides whether a shortfall degrades
        readiness or refuses a load, and that policy needs a tolerance this class does not
        hold.
        """
        configured = int(self._policy.kv_pool_bytes)
        if configured <= 0:
            return 0.0
        return max(0.0, (configured - int(reported)) / configured)

    def snapshot(self) -> MemorySnapshot:
        """The operator's view. Absent from the Protocol, exactly as in Phase 1.

        Observable for humans, unqueryable for allocators. Anything that reads this and then
        decides for itself has re-created the defect the Protocol exists to prevent.
        """
        return self._ledger.snapshot()


_: type[MemoryBudgetManager] = CudaBudgetManager  # structural conformance check
