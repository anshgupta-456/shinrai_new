"""Contract test suite for FairnessPolicy implementations."""

from __future__ import annotations

from spark.common.clock import SystemClock
from spark.common.ids import TenantId
from spark.common.result import Err, Ok
from spark.interfaces.scheduler import Cost, Throttled
from spark.scheduler.fairness import TokenBucketFairness


def test_fairness_token_bucket_charge_and_refund() -> None:
    clock = SystemClock()
    fairness = TokenBucketFairness(
        capacity=Cost(1000),
        refill_per_second=Cost(100),
        clock=clock,
    )

    tenant = TenantId("t1")

    # Charge within capacity
    outcome1 = fairness.try_charge(tenant, Cost(500))
    assert isinstance(outcome1, Ok)

    # Charge exceeding remaining capacity
    outcome2 = fairness.try_charge(tenant, Cost(600))
    # Narrowed before reaching `.error`: an unexpected Ok raised AttributeError rather
    # than failing the assertion, reporting the wrong defect.
    assert isinstance(outcome2, Err)
    assert isinstance(outcome2.error, Throttled)

    # Refund restores tokens
    fairness.refund(tenant, Cost(300))
    outcome3 = fairness.try_charge(tenant, Cost(300))
    assert isinstance(outcome3, Ok)
