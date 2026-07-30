from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from spark.common.ids import RequestId
from spark.common.units import Tokens
from spark.interfaces.runner import Chunk, FinishReason
from spark.scheduler.dispatch import CompletionRegistry


async def _fake_stream() -> AsyncIterator[Chunk]:
    yield Chunk(sequence=1, text="hello", tokens=Tokens(1), finish=None)
    yield Chunk(sequence=2, text=" world", tokens=Tokens(1), finish=FinishReason.STOP)


async def test_completion_registry_register_and_complete() -> None:
    registry = CompletionRegistry()
    req_id = RequestId("req-1")

    fut = registry.register(req_id, "mock-alias")
    assert registry.pending_count() == 1
    assert not fut.done()

    stream = _fake_stream()
    registry.complete(req_id, stream)

    assert registry.pending_count() == 0
    assert fut.done()
    assert fut.result() == stream


async def test_completion_registry_fail() -> None:
    registry = CompletionRegistry()
    req_id = RequestId("req-2")

    fut = registry.register(req_id, "mock-alias")
    err = RuntimeError("failed")
    registry.fail(req_id, err)

    assert registry.pending_count() == 0
    assert fut.done()
    with pytest.raises(RuntimeError, match="failed"):
        fut.result()


async def test_completion_registry_cancel() -> None:
    registry = CompletionRegistry()
    req_id = RequestId("req-3")

    fut = registry.register(req_id, "mock-alias")
    registry.cancel(req_id)

    assert registry.pending_count() == 0
    assert fut.done()
    assert fut.cancelled()
