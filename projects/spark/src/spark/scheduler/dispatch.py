"""Future-based completion registry for the scheduler loop dispatch.

Maps request IDs to asyncio Futures that the route handler awaits while the
scheduler loop processes the request and delivers the stream.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from spark.common.ids import RequestId
from spark.observability.logging import get_logger
from spark.scheduler.dispatch_registry import ExecutionResult

_log = get_logger("scheduler.dispatch")


class CompletionRegistry:
    """Maps RequestId → Future[AsyncIterator[ExecutionResult]].

    Carries whatever the dispatcher produced, without knowing which kind produced it: a stream
    of `Chunk` for generation, a one-item stream of `EmbeddingResult` for an embedding. The route
    that asked for a kind is the one place that narrows, which is correct — it knows what it
    asked for, and nothing between here and there needs to.


    The route handler registers a future before calling admission; the scheduler
    loop completes it once the runner's stream is ready. Single-threaded by
    construction — all access runs on the asyncio event loop.
    """

    def __init__(self) -> None:
        self._pending: dict[RequestId, asyncio.Future[AsyncIterator[ExecutionResult]]] = {}
        self._alias_counts: dict[str, int] = {}
        self._request_aliases: dict[RequestId, str] = {}

    def register(
        self, request_id: RequestId, alias: str
    ) -> asyncio.Future[AsyncIterator[ExecutionResult]]:
        """Park a future for this request.

        Does **not** consume a concurrency slot. Slot acquire/release happens around
        real dispatch (``begin_sequence`` / ``end_sequence``) so a model with
        ``max_concurrent_sequences=1`` is not permanently deferred by counting itself
        as already active before the scheduler has started it.
        """
        if request_id in self._pending:
            raise ValueError(f"request {request_id} already registered")
        loop = asyncio.get_event_loop()
        future: asyncio.Future[AsyncIterator[ExecutionResult]] = loop.create_future()
        self._pending[request_id] = future
        self._request_aliases[request_id] = alias
        return future

    def complete(self, request_id: RequestId, stream: AsyncIterator[ExecutionResult]) -> bool:
        """Hand the stream to whoever is waiting. ``False`` when nobody is.

        The return value is load-bearing, not informational. A future that is already
        done was cancelled out from under us — the route gave up while the scheduler
        was dispatching — so this stream will never be iterated and everything the
        dispatch acquired for it has to be released by the caller instead of by the
        stream's own ``finally``.
        """
        future = self._pending.pop(request_id, None)
        self._request_aliases.pop(request_id, None)
        if future is not None and not future.done():
            future.set_result(stream)
            return True
        return False

    def fail(self, request_id: RequestId, error: Exception) -> None:
        future = self._pending.pop(request_id, None)
        self._request_aliases.pop(request_id, None)
        if future is not None and not future.done():
            future.set_exception(error)

    def cancel(self, request_id: RequestId) -> None:
        future = self._pending.pop(request_id, None)
        self._request_aliases.pop(request_id, None)
        if future is not None and not future.done():
            future.cancel()

    def pending_count(self) -> int:
        return len(self._pending)

    def fail_all(self, error: Exception) -> None:
        """Fail all pending requests, typically during an engine crash."""
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(error)
        self._pending.clear()
        self._request_aliases.clear()
        self._alias_counts.clear()

    def begin_sequence(self, alias: str) -> None:
        """Acquire one concurrent-sequence slot for ``alias`` (dispatch starting)."""
        self._alias_counts[alias] = self._alias_counts.get(alias, 0) + 1

    def end_sequence(self, alias: str) -> None:
        """Release one concurrent-sequence slot (stream finished / abandoned)."""
        self._alias_counts[alias] = max(0, self._alias_counts.get(alias, 1) - 1)

    def active_sequences(self, alias: str) -> int:
        """In-flight dispatched sequences for ``alias`` (not merely registered)."""
        return self._alias_counts.get(alias, 0)
