from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace

import pytest

from spark.common.ids import RequestId
from spark.common.units import Tokens
from spark.interfaces.runner import Chunk, FinishReason
from spark.scheduler.dispatch import CompletionRegistry
from spark.scheduler.loop import _DispatchRelease, _wrap_stream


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


async def test_sequence_slots_are_independent_of_registration() -> None:
    """max_concurrent_sequences=1 must not be blocked by register()-before-dispatch.

    Historically register() incremented the alias count, so a sole pending request
    saw active>=1 and was deferred forever — Factory VLM (np=1) hung on /v1/generate.
    """
    registry = CompletionRegistry()
    fut = registry.register(RequestId("req-slot"), "factory-vlm")
    assert registry.active_sequences("factory-vlm") == 0
    assert registry.pending_count() == 1

    registry.begin_sequence("factory-vlm")
    assert registry.active_sequences("factory-vlm") == 1
    registry.complete(RequestId("req-slot"), _fake_stream())
    assert fut.done()
    assert registry.active_sequences("factory-vlm") == 1  # still in flight until end

    registry.end_sequence("factory-vlm")
    assert registry.active_sequences("factory-vlm") == 0


async def test_complete_reports_that_nobody_is_waiting() -> None:
    """A cancelled route must be distinguishable from a delivered stream.

    The scheduler releases the dispatch's slot on a False here. Returning None (or an
    unconditional True) puts that release out of reach and the slot is held forever.
    """
    registry = CompletionRegistry()
    req_id = RequestId("req-gone")

    fut = registry.register(req_id, "factory-vlm")
    assert registry.complete(req_id, _fake_stream()) is True

    fut2 = registry.register(RequestId("req-gone-2"), "factory-vlm")
    fut2.cancel()
    assert registry.complete(RequestId("req-gone-2"), _fake_stream()) is False
    assert fut.done()


async def test_a_never_iterated_stream_still_gives_its_slot_back() -> None:
    """The regression: an async generator's `finally` needs someone to start it.

    `_tick` builds the wrapped stream and hands it over; the route reaches its first
    `__anext__` a tick later. A client that disconnects inside that window leaves the
    generator un-started, so its `finally` never runs. Before the release became an
    object `_tick` could fire itself, the slot stayed held — and on an alias with
    max_concurrent_sequences=1 that alias never dispatched again, because `_deferred`
    has no expiry.
    """
    registry = CompletionRegistry()
    alias = "factory-vlm"

    async def raw() -> AsyncIterator[Chunk]:
        yield Chunk(sequence=1, text="x", tokens=Tokens(1), finish=FinishReason.STOP)

    registry.begin_sequence(alias)
    release = _DispatchRelease(
        completions=registry,
        alias=alias,
        inflight=None,
        digest=None,
        runner=None,  # type: ignore[arg-type]  — unreachable: no session on this request
        req=SimpleNamespace(payload=SimpleNamespace(session=None), lease=None),  # type: ignore[arg-type]
        memory=None,  # type: ignore[arg-type]
    )
    stream = _wrap_stream(
        raw(),
        None,  # type: ignore[arg-type]
        SimpleNamespace(payload=SimpleNamespace(session=None), lease=None),  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        release=release,
    )
    assert registry.active_sequences(alias) == 1

    # Exactly what `_tick` does when `complete()` finds no one waiting.
    await stream.aclose()
    await release()

    assert registry.active_sequences(alias) == 0


async def test_the_release_is_idempotent_across_both_callers() -> None:
    """The normal path and the abandon path can both fire; the slot moves once."""
    registry = CompletionRegistry()
    alias = "factory-vlm"
    registry.begin_sequence(alias)
    registry.begin_sequence(alias)
    assert registry.active_sequences(alias) == 2

    release = _DispatchRelease(
        completions=registry,
        alias=alias,
        inflight=None,
        digest=None,
        runner=None,  # type: ignore[arg-type]
        req=SimpleNamespace(payload=SimpleNamespace(session=None), lease=None),  # type: ignore[arg-type]
        memory=None,  # type: ignore[arg-type]
    )
    await release()
    release.abandoned()
    await release()

    assert registry.active_sequences(alias) == 1, "one dispatch must return exactly one slot"
