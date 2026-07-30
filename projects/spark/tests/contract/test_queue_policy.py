"""Contract test suite for QueuePolicy implementations."""

from __future__ import annotations

from spark.common.cancel import CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, QueueId, RequestId, SessionId, TenantId
from spark.common.result import Err, Ok
from spark.common.units import Millis, Nanos, Tokens
from spark.interfaces.runner import ExecuteKind, ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import Cost, Priority, Rejected, ScheduledRequest
from spark.scheduler.queues import BoundedQueuePolicy


async def test_bounded_queue_policy_enqueue_and_drain() -> None:
    clock = SystemClock()
    queues = BoundedQueuePolicy(
        depths={
            WorkloadClass.INTERACTIVE: 2,
            WorkloadClass.BULK: 2,
            WorkloadClass.MAINTENANCE: 2,
        },
        clock=clock,
    )

    ctx = RequestContext(
        tenant=TenantId("t1"),
        request_id=RequestId("r1"),
        session=SessionId("s1"),
        deadline=Deadline.after(clock, Millis(1000)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        workload=WorkloadClass.INTERACTIVE,
    )

    exec_req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=ModelDigest("0" * 64),
        session=SessionId("s1"),
        prompt="hello",
        est_prompt_tokens=Tokens(5),
        max_output_tokens=Tokens(10),
    )

    req1 = ScheduledRequest(
        ctx=ctx,
        alias=ModelAlias("default"),
        needs=RequiredCapabilities(modalities=frozenset()),
        payload=exec_req,
        est_prompt_tokens=Tokens(5),
        est_output_tokens=Tokens(10),
        cost=Cost(10),
        priority=Priority.INTERACTIVE,
    )

    # First offer succeeds
    res1 = await queues.offer(req1)
    assert isinstance(res1, Ok)
    assert queues.depth(QueueId("interactive")) == 1

    # Second offer succeeds
    res2 = await queues.offer(req1)
    assert isinstance(res2, Ok)
    assert queues.depth(QueueId("interactive")) == 2

    # Third offer rejects due to depth limit = 2
    res3 = await queues.offer(req1)
    # Narrowed before reaching `.error`: on an unexpected Ok the old form raised
    # AttributeError instead of failing the assertion, which reports the wrong defect.
    assert isinstance(res3, Err)
    assert isinstance(res3.error, Rejected)
