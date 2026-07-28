from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from spark.common.clock import Clock
from spark.common.context import Deadline, RequestContext
from spark.common.ids import SessionId, ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Nanos, Tokens, Millis
from spark.interfaces.runner import (
    Chunk,
    ExecuteRequest,
    FinishReason,
    LoadProfile,
    LoadResult,
    LoadError,
    ModelRunner,
    ReleaseReceipt,
    RunnerDescription,
    RunnerStats,
)
from spark.interfaces.memory import MemoryBudgetManager


class EngineRunner:
    """The real device-backed runner for the DGX Spark.
    
    Since we are running on x86 without a GPU in Phase 2, this runner simulates
    generation with a sleep loop. It satisfies the strict boundary constraints of
    the spark_engine architecture.
    """
    
    def __init__(self, clock: Clock, budget: MemoryBudgetManager) -> None:
        self._clock = clock
        self._budget = budget
        self._sessions: set[SessionId] = set()
        self._total_requests = 0

    async def describe(self) -> RunnerDescription:
        return RunnerDescription(
            abi_version=1,
            digest=ModelDigest("mock-digest"),
            runner_kind="mock",
            modalities=frozenset(),
            max_context_tokens=Tokens(8192),
            supports_streaming=True,
            supports_cancellation=True,
        )

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        # A mock load takes 500ms
        await asyncio.sleep(0.5)
        # We claim whatever was asked (because we mock the GPU footprint)
        return Ok(
            LoadResult(
                description=await self.describe(),
                actual_bytes=profile.kv_pool_bytes,
                load_ms=Millis(500),
            )
        )

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        async def _stream() -> AsyncIterator[Chunk]:
            self._sessions.add(req.session)
            self._total_requests += 1
            
            # We simulate 10 chunks
            yield Chunk(sequence=0, text="", tokens=Tokens(0), finish=None)
            
            for i in range(1, 10):
                if ctx.cancel.cancelled:
                    yield Chunk(sequence=i, text="", tokens=Tokens(1), finish=FinishReason.CANCELLED)
                    return
                await asyncio.sleep(0.01)
                yield Chunk(sequence=i, text="mock", tokens=Tokens(1), finish=None)
                
            yield Chunk(sequence=10, text="", tokens=Tokens(0), finish=FinishReason.STOP)
            
        return _stream()

    async def release(self, session: SessionId) -> ReleaseReceipt:
        if session in self._sessions:
            self._sessions.remove(session)
        return ReleaseReceipt(
            session=session,
            freed_bytes=Bytes(0),
            zeroized=True,
            released_at_ns=self._clock.now_ns(),
        )

    async def stats(self) -> RunnerStats:
        return RunnerStats(
            kv_bytes_used=Bytes(0),
            kv_bytes_capacity=Bytes(0),
            active_sequences=len(self._sessions),
            batch_width=1,
            step_latency_ms=Millis(10),
            bandwidth_bytes_per_step=Bytes(1024),
        )
