"""Leases, fences, and the sweeper that makes a dead holder harmless.

Memory here is lent, never given. A holder receives bytes with an expiry and keeps them
only by renewing; stop renewing and the reservation is reclaimed. That inversion is what
makes a crashed engine, a wedged runner or a client that vanished mid-stream recoverable
without anybody noticing it died — the alternative is a ledger that only ever grows,
which on a GPU means the machine is finished until it is restarted.

The **fence** is the second half of the same problem. Reclaiming a lease frees the bytes
for somebody else, so the previous holder must be prevented from still writing to them.
It cannot be *asked* to stop — it may be a process that is not responding, which is why
its lease expired. So every reservation carries a monotonic fence, and the write path
checks it: a holder whose fence is behind the current one is refused. Two holders
believing they own the same bytes is the one failure mode with no recovery and no log
entry, because the symptom is another tenant's tokens appearing in an answer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, replace
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import LeaseId, TenantId, new_lease_id
from spark.common.units import Bytes, Millis, Nanos, to_millis
from spark.interfaces.memory import PoolId
from spark.observability.logging import get_logger

SWEEPER_COMPONENT: Final = "memory.sweeper"


@dataclass(frozen=True, slots=True)
class Lease:
    """Custody of a byte range, for a bounded time.

    Immutable: a renewal or a commit produces a new value rather than mutating this one,
    so a caller holding a ``Lease`` is holding a fact about a moment and cannot be
    surprised by it changing underneath.
    """

    id: LeaseId
    tenant: TenantId
    pool: PoolId
    reserved: Bytes
    committed: Bytes | None
    """``None`` until the holder reports what it actually used."""
    fence: int
    ttl: Millis
    expires_at: Deadline
    issued_at_ns: Nanos
    renewals: int = 0

    @property
    def charged(self) -> Bytes:
        """What the ledger counts.

        The reservation until commit, and reality afterwards. Continuing to charge a
        superseded estimate would either hide memory that is in use or hold bytes that
        are not — and the second one is how a machine ends up refusing work it could
        have done.
        """
        return self.reserved if self.committed is None else self.committed

    def expired(self, clock: Clock) -> bool:
        return self.expires_at.expired(clock)

    def age(self, clock: Clock) -> Millis:
        return to_millis(Nanos(clock.now_ns() - self.issued_at_ns))


class LeaseTable:
    """The book of record: which leases exist, and what each one is charged.

    Per-pool and per-tenant totals are maintained incrementally rather than summed on
    demand. With a 4,096-lease ceiling, recomputing on every admission would put a
    4,096-element scan on the request path for a number that changes by one.
    """

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._leases: dict[LeaseId, Lease] = {}
        self._by_pool: dict[PoolId, int] = dict.fromkeys(PoolId, 0)
        # Keyed by (tenant, pool) because the tenant quota is a per-pool rule: see
        # `BudgetPolicy.tenant_ceiling`. A tenant total is derived from this rather than
        # tracked separately, so the two can never disagree.
        self._by_tenant: dict[tuple[TenantId, PoolId], int] = {}
        self._fence = 0

    def __len__(self) -> int:
        return len(self._leases)

    def __iter__(self) -> Iterator[Lease]:
        return iter(tuple(self._leases.values()))

    @property
    def fence(self) -> int:
        """The highest fence issued. Monotonic for the life of the process."""
        return self._fence

    def get(self, lease: LeaseId) -> Lease | None:
        return self._leases.get(lease)

    def pool_bytes(self, pool: PoolId) -> Bytes:
        return Bytes(self._by_pool[pool])

    def tenant_pool_bytes(self, tenant: TenantId, pool: PoolId) -> Bytes:
        return Bytes(self._by_tenant.get((tenant, pool), 0))

    def tenant_bytes(self, tenant: TenantId) -> Bytes:
        return Bytes(
            sum(amount for (owner, _), amount in self._by_tenant.items() if owner == tenant)
        )

    def total_bytes(self) -> Bytes:
        return Bytes(sum(self._by_pool.values()))

    def tenants(self) -> int:
        """How many distinct tenants hold bytes right now."""
        return len({owner for owner, _ in self._by_tenant})

    def pool_leases(self, pool: PoolId) -> int:
        return sum(1 for lease in self._leases.values() if lease.pool == pool)

    def oldest_age(self) -> Millis:
        """Age of the longest-lived live lease. Zero when there are none.

        A rising floor here is the signature of a leak: leases that are renewed forever
        and never released look exactly like healthy load in every other metric.
        """
        if not self._leases:
            return Millis(0)
        return max(lease.age(self._clock) for lease in self._leases.values())

    def issue(self, tenant: TenantId, pool: PoolId, amount: Bytes, ttl: Millis) -> Lease:
        """Mint a lease. The caller has already decided the bytes are available."""
        self._fence += 1
        lease = Lease(
            id=new_lease_id(self._clock),
            tenant=tenant,
            pool=pool,
            reserved=amount,
            committed=None,
            fence=self._fence,
            ttl=ttl,
            expires_at=Deadline.after(self._clock, ttl),
            issued_at_ns=self._clock.now_ns(),
        )
        self._leases[lease.id] = lease
        self._charge(lease.tenant, lease.pool, int(amount))
        return lease

    def renew(self, lease: Lease) -> Lease:
        """Extend the expiry. The fence is unchanged.

        Renewal is the same custody continuing, so bumping the fence would invalidate
        the holder's own writes — the fence advances only when custody *changes hands*.
        """
        renewed = replace(
            lease,
            expires_at=Deadline.after(self._clock, lease.ttl),
            renewals=lease.renewals + 1,
        )
        self._leases[renewed.id] = renewed
        return renewed

    def settle(self, lease: Lease, actual: Bytes) -> Lease:
        """Record what was really used, adjusting the totals by the difference."""
        settled = replace(lease, committed=actual)
        self._leases[settled.id] = settled
        self._charge(lease.tenant, lease.pool, int(actual) - int(lease.charged))
        return settled

    def drop(self, lease: LeaseId) -> Lease | None:
        """Remove and uncharge. Returns ``None`` if it was already gone."""
        removed = self._leases.pop(lease, None)
        if removed is None:
            return None
        self._charge(removed.tenant, removed.pool, -int(removed.charged))
        return removed

    def expired(self) -> tuple[Lease, ...]:
        return tuple(lease for lease in self._leases.values() if lease.expired(self._clock))

    def soonest_expiry_ms(self) -> Millis | None:
        """How long until the next lease frees its bytes, for ``retry_after_ms``.

        A denial that says "try again" without saying when invites either a tight retry
        loop or a client that gives up on work that would have succeeded in 200 ms.
        """
        if not self._leases:
            return None
        return min(lease.expires_at.remaining(self._clock) for lease in self._leases.values())

    def _charge(self, tenant: TenantId, pool: PoolId, delta: int) -> None:
        self._by_pool[pool] += delta
        key = (tenant, pool)
        remaining = self._by_tenant.get(key, 0) + delta
        if remaining:
            self._by_tenant[key] = remaining
        else:
            # Drop the key rather than leaving a zero. `tenants()` is a count of tenants
            # holding bytes now, and a dict that only ever grows would turn it into a
            # count of every tenant ever seen — which is also a record of who used the
            # machine, on a server whose premise is that it keeps no such record.
            self._by_tenant.pop(key, None)


class TTLSweeper:
    """Periodically calls a reclaim function. That is the whole of it.

    Deliberately generic: it knows nothing about memory, so the same loop covers KV
    sessions later without inheriting the budget manager's state. It is a **backstop**,
    never the mechanism — the normal path releases a lease when the work finishes, and a
    lease that reaches the sweeper is evidence that something failed to clean up.
    """

    def __init__(
        self,
        reclaim: Callable[[], Awaitable[int]],
        clock: Clock,
        *,
        interval: Millis,
        logger: Any | None = None,
    ) -> None:
        if interval <= 0:
            raise ValueError(f"sweeper interval must be positive, got {interval}")
        self._reclaim = reclaim
        self._clock = clock
        self._interval = interval
        self._log = logger if logger is not None else get_logger(SWEEPER_COMPONENT)
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        """False if the task was never started, or if it has ended for any reason.

        Read by the owner's readiness probe. A sweeper that died silently turns bounded
        lease lifetime — a correctness control — into a slow leak that nothing reports.
        """
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name=SWEEPER_COMPONENT)

    async def stop(self, deadline: Deadline) -> None:
        """Cancel and wait, but never past the deadline."""
        task = self._task
        self._task = None
        if task is None or task.done():
            return
        task.cancel()
        remaining = deadline.remaining(self._clock)
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=remaining / 1000)
        except (TimeoutError, asyncio.CancelledError):
            # Both are acceptable outcomes of cancelling. The sweeper holds no resource
            # whose release matters at shutdown: the process is about to exit, and every
            # byte it tracks goes with it.
            return

    async def _run(self) -> None:
        while True:
            try:
                await self._clock.sleep(self._interval)
                reclaimed = await self._reclaim()
            except asyncio.CancelledError:
                raise
            except Exception:
                # Continue. A reclaim that raised once must not stop every future sweep,
                # because the failure mode of a stopped sweeper is unbounded growth.
                self._log.exception("sweep_failed", component=SWEEPER_COMPONENT)
                continue
            if reclaimed:
                self._log.warning(
                    "leases_reclaimed", component=SWEEPER_COMPONENT, reclaimed=reclaimed
                )
