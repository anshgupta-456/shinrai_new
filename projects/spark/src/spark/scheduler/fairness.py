"""Per-tenant fairness via token buckets.

Charged at admission, refunded on rejection. Without the refund a tenant whose
requests are dropped pays for work that never ran — their throughput degrades for
reasons they cannot observe.

Time is measured via wall-clock milliseconds (``Clock.wall_ms``), since bucket
refill is a rate over real-world elapsed time, not monotonic ticks.
"""

from __future__ import annotations

from spark.common.clock import Clock
from spark.common.ids import TenantId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Millis
from spark.interfaces.scheduler import (
    BucketState,
    Cost,
    FairnessPolicy,
    Throttled,
    ThrottleReason,
)


class TokenBucketFairness:
    """Implements :class:`FairnessPolicy`.

    Per-tenant buckets start full. Each ``try_charge`` refills by elapsed wall time,
    then deducts. If the bucket is insufficient, the tenant is throttled with a
    ``retry_after_ms`` derived from the shortfall and refill rate.
    """

    def __init__(self, capacity: Cost, refill_per_second: Cost, clock: Clock) -> None:
        self._capacity = capacity
        self._refill_per_second = refill_per_second
        self._clock = clock
        self._tokens: dict[TenantId, float] = {}
        self._last_update: dict[TenantId, int] = {}

    def _refill(self, tenant: TenantId, now_ms: int) -> float:
        current = self._tokens.get(tenant, float(self._capacity))
        last = self._last_update.get(tenant, now_ms)

        elapsed_sec = max(0, now_ms - last) / 1000.0
        refill = elapsed_sec * float(self._refill_per_second)

        new_val = min(float(self._capacity), current + refill)
        self._tokens[tenant] = new_val
        self._last_update[tenant] = now_ms
        return new_val

    def try_charge(self, tenant: TenantId, cost: Cost) -> Outcome[None, Throttled]:
        now_ms = self._clock.wall_ms()
        current = self._refill(tenant, now_ms)

        if float(cost) > float(self._capacity):
            return Err(Throttled(reason=ThrottleReason.BURST_EXCEEDED, retry_after_ms=Millis(0)))

        if current < float(cost):
            shortfall = float(cost) - current
            rps = float(self._refill_per_second)
            wait_s = shortfall / rps if rps > 0 else float("inf")
            wait_ms = Millis(int(wait_s * 1000))
            return Err(Throttled(reason=ThrottleReason.BUCKET_EMPTY, retry_after_ms=wait_ms))

        self._tokens[tenant] = current - float(cost)
        return Ok(None)

    def refund(self, tenant: TenantId, cost: Cost) -> None:
        now_ms = self._clock.wall_ms()
        current = self._refill(tenant, now_ms)
        self._tokens[tenant] = min(float(self._capacity), current + float(cost))

    def snapshot(self, tenant: TenantId) -> BucketState:
        now_ms = self._clock.wall_ms()
        current = self._refill(tenant, now_ms)
        return BucketState(
            tenant=tenant,
            available=Cost(int(current)),
            capacity=self._capacity,
            refill_per_second=self._refill_per_second,
        )


_: type[FairnessPolicy] = TokenBucketFairness  # structural conformance check
