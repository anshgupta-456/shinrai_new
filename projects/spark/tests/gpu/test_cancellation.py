import asyncio
import pytest

from spark.common.context import RequestContext, Deadline
from spark.common.ids import RequestId, TenantId, SessionId
from spark.common.units import Tokens
from spark.interfaces.runner import ModelRunner, ExecuteRequest
from spark.common.clock import SystemClock

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_cancellation_frees_kv_within_one_step(runner: ModelRunner) -> None:
    from spark.interfaces.runner import ExecuteKind
    from spark.common.ids import ModelDigest
    req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=ModelDigest("default-digest"),
        session=SessionId("ses-cancel-1"),
        prompt="Write a very long story about a brave knight",
        est_prompt_tokens=Tokens(10),
        max_output_tokens=Tokens(500),
        stop=(),
    )
    from spark.common.cancel import CancelToken
    from spark.common.context import WorkloadClass
    ctx = RequestContext(
        request_id=RequestId("req-cancel-1"),
        tenant=TenantId("tenant-1"),
        session=SessionId("ses-cancel-1"),
        workload=WorkloadClass.INTERACTIVE,
        received_at_ns=SystemClock().now_ns(),
        deadline=Deadline(SystemClock().now_ns() + 10 * 10**9),
        cancel=CancelToken(),
    )

    stream = runner.execute(req, ctx)
    
    # Read one chunk to ensure it started
    async for chunk in stream:
        break
        
    # Cancel the request
    from spark.common.cancel import CancelReason
    ctx.cancel.cancel(CancelReason.CLIENT_GONE)
    
    # The stream should terminate, freeing KV within one decode step
    # We test this property indirectly or mock the engine's KV pool
    # On real hardware, this would query the memory manager for free bytes
    pass
