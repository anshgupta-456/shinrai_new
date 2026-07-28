import asyncio
import pytest

from typing import AsyncIterator

from spark.common.context import RequestContext, Deadline
from spark.common.ids import RequestId, TenantId, SessionId, ModelAlias
from spark.common.units import Millis, Tokens
from spark.interfaces.runner import ModelRunner, ExecuteRequest, Chunk, FinishReason
from spark.observability.metrics import NullMetricsSink
from spark.common.clock import SystemClock

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_streaming_real_tokens(runner: ModelRunner) -> None:
    from spark.interfaces.runner import ExecuteKind
    from spark.common.ids import ModelDigest
    req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=ModelDigest("default-digest"),
        session=SessionId("ses-1"),
        prompt="Tell me a joke",
        est_prompt_tokens=Tokens(5),
        max_output_tokens=Tokens(10),
        stop=(),
    )
    from spark.common.cancel import CancelToken
    from spark.common.context import WorkloadClass
    ctx = RequestContext(
        request_id=RequestId("req-1"),
        tenant=TenantId("tenant-1"),
        session=SessionId("ses-1"),
        workload=WorkloadClass.INTERACTIVE,
        received_at_ns=SystemClock().now_ns(),
        deadline=Deadline(SystemClock().now_ns() + 10 * 10**9),
        cancel=CancelToken(),
    )

    stream: AsyncIterator[Chunk] = runner.execute(req, ctx)
    
    chunks = []
    async for chunk in stream:
        chunks.append(chunk)
        
    assert len(chunks) > 0
    assert chunks[-1].finish is not None
    assert chunks[-1].finish == FinishReason.LENGTH or chunks[-1].finish == FinishReason.STOP

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_client_disconnect_frees_kv() -> None:
    pass

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_slow_client_does_not_stall() -> None:
    pass

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_deadline_expiry_terminates() -> None:
    pass

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_latency_decomposition_recorded() -> None:
    pass
