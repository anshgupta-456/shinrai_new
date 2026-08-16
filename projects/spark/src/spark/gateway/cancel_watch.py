"""HTTP disconnect → CancelToken (B6).

Routes create a CancelToken at admission time; without this helper a client abort
never flips the token, so queued/generating work can keep running until natural
completion. Engine IPC cancel still frees KV when the token fires.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import TypeVar

from fastapi import Request

from spark.common.cancel import CancelReason, CancelToken
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

T = TypeVar("T")

_POLL_S = 0.25
_log = get_logger("gateway.cancel_watch")
CANCELS_TOTAL = metric_name("scheduler", "cancels_total")


def _note_client_gone(request: Request, cancel: CancelToken) -> None:
    if cancel.cancelled:
        return
    cancel.cancel(CancelReason.CLIENT_GONE)
    metrics = getattr(getattr(request, "app", None), "state", None)
    sink = getattr(metrics, "metrics", None) if metrics is not None else None
    if sink is not None and hasattr(sink, "counter"):
        sink.counter(CANCELS_TOTAL, {"reason": CancelReason.CLIENT_GONE.value}).inc()
    _log.info("http_client_gone", reason=CancelReason.CLIENT_GONE.value)


async def watch_disconnect(request: Request, cancel: CancelToken) -> None:
    """Poll until the client disconnects or the watcher is cancelled."""
    try:
        while not cancel.cancelled:
            if await request.is_disconnected():
                _note_client_gone(request, cancel)
                return
            await asyncio.sleep(_POLL_S)
    except asyncio.CancelledError:
        return


async def run_with_disconnect_watch(
    request: Request,
    cancel: CancelToken,
    work: Callable[[], Awaitable[T]],
) -> T:
    """Run unary route work while watching for HTTP disconnect."""
    watcher = asyncio.create_task(watch_disconnect(request, cancel))
    try:
        return await work()
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass


async def aiter_with_disconnect_watch(
    request: Request,
    cancel: CancelToken,
    chunks: AsyncIterator[T],
) -> AsyncIterator[T]:
    """Yield an SSE/stream while watching for HTTP disconnect."""
    watcher = asyncio.create_task(watch_disconnect(request, cancel))
    try:
        async for item in chunks:
            if cancel.cancelled:
                break
            if await request.is_disconnected():
                _note_client_gone(request, cancel)
                break
            yield item
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
