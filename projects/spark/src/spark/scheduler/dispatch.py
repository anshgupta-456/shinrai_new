"""Future-based completion registry for the scheduler loop dispatch.

Maps request IDs to asyncio Futures that the route handler awaits while the
scheduler loop processes the request and delivers the stream.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from spark.common.ids import RequestId
from spark.interfaces.runner import Chunk
from spark.observability.logging import get_logger

_log = get_logger("scheduler.dispatch")


class CompletionRegistry:
    """Maps RequestId → Future[AsyncIterator[Chunk]].

    The route handler registers a future before calling admission; the scheduler
    loop completes it once the runner's stream is ready. Single-threaded by
    construction — all access runs on the asyncio event loop.
    """

    def __init__(self) -> None:
        self._pending: dict[RequestId, asyncio.Future[AsyncIterator[Chunk]]] = {}

    def register(self, request_id: RequestId) -> asyncio.Future[AsyncIterator[Chunk]]:
        if request_id in self._pending:
            raise ValueError(f"request {request_id} already registered")
        future: asyncio.Future[AsyncIterator[Chunk]] = asyncio.get_event_loop().create_future()
        self._pending[request_id] = future
        return future

    def complete(self, request_id: RequestId, stream: AsyncIterator[Chunk]) -> None:
        future = self._pending.pop(request_id, None)
        if future is not None and not future.done():
            future.set_result(stream)

    def fail(self, request_id: RequestId, error: Exception) -> None:
        future = self._pending.pop(request_id, None)
        if future is not None and not future.done():
            future.set_exception(error)

    def cancel(self, request_id: RequestId) -> None:
        future = self._pending.pop(request_id, None)
        if future is not None and not future.done():
            future.cancel()

    def pending_count(self) -> int:
        return len(self._pending)
