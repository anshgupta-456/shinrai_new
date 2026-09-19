"""KV must come back — on every termination path, without the sweeper.

These tests exist because two leaks lived in this codebase and were invisible to every
test that existed. Both were harmless while ``NullRunner`` held no memory and both become
pool-exhausting bugs the moment a GPU is behind them:

*Leak 1.* ``AdmissionController`` reserved KV and the lease reached nothing —
``ScheduledRequest`` had no field to carry it, so the scheduler loop could not release it.
``_wrap_stream`` carried a ``del memory``, a placeholder for the release that was never
written. Every admitted request held its reservation until the 60-second TTL sweeper fired.

*Leak 2.* The gateway synthesises ``ses-<request_id>`` when a client sends no session id and
the runner charges KV under that name, but ``_wrap_stream`` released ``ctx.session`` — which
is ``None`` in exactly that case. Every session-less request leaked a runner KV entry
permanently.

**The clause that makes these tests real is "without the sweeper".** With a 60-second TTL
and a test that waits, a leak passes. So nothing here advances the clock, and the assertions
are made the instant the stream closes.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Final

import pytest

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import FakeClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, RequestId, SessionId, TenantId
from spark.common.result import Ok, is_ok
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.memory import PoolId, ReservationRequest
from spark.interfaces.model_manager import RunnerHandle
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    Modality,
    RequiredCapabilities,
    RunnerDescription,
)
from spark.interfaces.scheduler import Cost, DispatchBudget, Priority, ScheduledRequest
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.observability.metrics import NullMetricsSink
from spark.plugins.adapters.null import NullPolicy, NullProfile, NullRunner
from spark.scheduler.dispatch import CompletionRegistry
from spark.scheduler.dispatch_registry import DispatchRegistry
from spark.scheduler.loop import SchedulerLoop, _DispatchRelease, _wrap_stream

DIGEST: Final = "sha256:" + "a" * 64
TENANT: Final = TenantId("desktop-a")
REQUESTS: Final = 25
"""Enough that a per-request leak is unambiguous, few enough to stay fast."""


@dataclass(frozen=True, slots=True)
class _Harness:
    memory: InMemoryBudgetManager
    runner: NullRunner
    clock: FakeClock


async def _harness(*, chunks: int = 4) -> _Harness:
    clock = FakeClock()
    memory = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=Bytes(64 * 1024**3),
            reserve_bytes=Bytes(1024**3),
            kv_pool_bytes=Bytes(32 * 1024**3),
            lease_ttl=Millis(60_000),
            max_leases=4096,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=100.0,
        ),
        clock,
        NullMetricsSink(),
    )
    description = RunnerDescription(
        abi_version=ABI_VERSION,
        digest=DIGEST,  # type: ignore[arg-type]  # a digest-shaped literal
        runner_kind="null",
        modalities=frozenset({Modality.TEXT}),
        max_context_tokens=Tokens(8192),
        supports_streaming=True,
        supports_cancellation=True,
    )
    runner = NullRunner(
        NullProfile(
            description=description,
            weight_bytes=Bytes(1024),
            kv_spec=KVTerms.anchor(),
            kv_capacity=Bytes(16 * 1024**3),
        ),
        clock,
        TwoTermKVCostModel(),
        NullPolicy(tokens_per_chunk=Tokens(1), response_tokens=Tokens(chunks)),
    )
    loaded = await runner.load(
        LoadProfile(
            digest=DIGEST,  # type: ignore[arg-type]
            max_context_tokens=Tokens(8192),
            kv_pool_bytes=Bytes(16 * 1024**3),
            lease="weights-lease",  # type: ignore[arg-type]
            fence=1,
        )
    )
    assert is_ok(loaded)
    return _Harness(memory=memory, runner=runner, clock=clock)


async def _admit(harness: _Harness, index: int, *, session_id: str | None) -> ScheduledRequest:
    """Reserve KV the way admission does, and attach the lease the way admission does."""
    reserved = await harness.memory.try_reserve(
        ReservationRequest(
            tenant=TENANT,
            pool=PoolId.KV,
            requested=Bytes(1_000_000),
            workload=WorkloadClass.INTERACTIVE,
            ttl=Millis(60_000),
        )
    )
    assert isinstance(reserved, Ok)
    request_id = RequestId(f"req-{index}")
    ctx = RequestContext(
        request_id=request_id,
        tenant=TENANT,
        session=SessionId(session_id) if session_id else None,
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(harness.clock, Millis(30_000)),
        received_at_ns=Nanos(harness.clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )
    payload = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=DIGEST,  # type: ignore[arg-type]
        # Exactly what the gateway does, and the source of leak 2: when the client sends no
        # session id the runner is charged under a synthesised one that ctx does not carry.
        session=ctx.session or SessionId(f"ses-{request_id}"),
        prompt="hello",
        est_prompt_tokens=Tokens(8),
        max_output_tokens=Tokens(16),
    )
    return ScheduledRequest(
        ctx=ctx,
        alias=ModelAlias("shinrai-genius"),
        needs=RequiredCapabilities(),
        payload=payload,
        est_prompt_tokens=Tokens(8),
        est_output_tokens=Tokens(16),
        cost=Cost(8),
        priority=Priority.of(ctx.workload),
        lease=reserved.value.lease,
        fence=reserved.value.fence,
    )


def _stream(harness: _Harness, req: ScheduledRequest) -> AsyncIterator[object]:
    return _wrap_stream(
        harness.runner.execute(req.payload, req.ctx),
        harness.runner,
        req,
        harness.memory,
        harness.clock,
        NullMetricsSink(),
    )


async def _assert_nothing_outstanding(harness: _Harness, label: str) -> None:
    """The whole suite, in one assertion, and never after advancing the clock."""
    snapshot = harness.memory.snapshot()
    stats = await harness.runner.stats()
    assert snapshot.leases == 0, f"{label}: {snapshot.leases} leases outstanding"
    assert stats.active_sequences == 0, f"{label}: {stats.active_sequences} runner sequences held"


# -- the property, across every way a request can end -----------------------------------


@pytest.mark.parametrize("session_id", ["sess-supplied", None], ids=["with_session", "no_session"])
async def test_completed_requests_leave_nothing_outstanding(session_id: str | None) -> None:
    """The base case, and the one that catches leak 2 via the ``None`` parameter."""
    harness = await _harness()
    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=session_id)
        async for _ in _stream(harness, req):
            pass
    await _assert_nothing_outstanding(harness, f"completed(session={session_id})")


async def test_cancelled_mid_stream_leaves_nothing_outstanding() -> None:
    """A departed client must not hold KV. Cleanup is in ``finally``, so the close does it."""
    harness = await _harness(chunks=32)
    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        stream = _stream(harness, req)
        async for _ in stream:
            req.ctx.cancel.cancel(CancelReason.CLIENT_GONE)
        await stream.aclose()  # type: ignore[attr-defined]
    await _assert_nothing_outstanding(harness, "cancelled")


async def test_client_disconnect_leaves_nothing_outstanding() -> None:
    """Abandon the generator after one chunk, as a dropped connection does.

    The generator is closed without exhausting it, which is the path that only a ``finally``
    covers — and the reason the release cannot live after the ``async for``.
    """
    harness = await _harness(chunks=32)
    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        stream = _stream(harness, req)
        async for _ in stream:
            break
        await stream.aclose()  # type: ignore[attr-defined]
    await _assert_nothing_outstanding(harness, "disconnected")


async def test_an_expired_deadline_leaves_nothing_outstanding() -> None:
    """The runner terminates on the deadline; the lease must still come back."""
    harness = await _harness(chunks=32)
    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        harness.clock.advance(Millis(60_001))
        async for _ in _stream(harness, req):
            pass
    await _assert_nothing_outstanding(harness, "deadline")


async def test_an_exception_mid_stream_leaves_nothing_outstanding() -> None:
    """A consumer that raises is still a consumer that has gone."""
    harness = await _harness(chunks=32)

    class _BoomError(RuntimeError):
        pass

    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        stream = _stream(harness, req)
        with pytest.raises(_BoomError):
            async for _ in stream:
                raise _BoomError
        await stream.aclose()  # type: ignore[attr-defined]
    await _assert_nothing_outstanding(harness, "exception")


async def test_the_sweeper_is_a_backstop_and_did_not_fire() -> None:
    """Nothing above relies on expiry, and this proves it rather than assuming it.

    If the release path regressed, the tests above would still pass on a suite that advanced
    the clock. So: run the requests, then assert the sweeper finds nothing to reclaim. A
    non-zero count here means the release path is not doing the work.
    """
    harness = await _harness()
    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        async for _ in _stream(harness, req):
            pass

    reclaimed = await harness.memory.sweep_expired()
    assert reclaimed == 0, f"the sweeper reclaimed {reclaimed} leases; releases are not working"


# -- the termination path none of the above covers: the stream nobody ever started -------


def _dispatch_release(
    harness: _Harness, req: ScheduledRequest, registry: CompletionRegistry
) -> _DispatchRelease:
    """The release `_tick` builds, with this harness's real runner and budget manager."""
    return _DispatchRelease(
        completions=registry,
        alias=str(req.alias),
        inflight=None,
        digest=None,
        runner=harness.runner,
        req=req,
        memory=harness.memory,
    )


async def test_a_never_started_stream_leaves_nothing_outstanding() -> None:
    """Every test above starts iterating before it closes. This one never does.

    That distinction is the whole bug. `_wrap_stream` is an async generator, so its
    `finally` — which every other path here relies on — is not entered until the first
    `__anext__`, and `aclose()` on an un-started generator does not run the body either.
    `_tick` builds the stream and hands it to `complete()`; the route reaches its first
    pull an event loop tick later, and a client that disconnects inside that window leaves
    a generator that is closed without ever having run.

    Nothing came back on that path: not the KV lease, not the runner sequence, and not the
    concurrency slot — and the slot is the one that stops the box, because an alias with
    max_concurrent_sequences=1 then never dispatches again and `_deferred` has no expiry.
    """
    harness = await _harness(chunks=32)
    registry = CompletionRegistry()

    for index in range(REQUESTS):
        req = await _admit(harness, index, session_id=None)
        registry.begin_sequence(str(req.alias))
        release = _dispatch_release(harness, req, registry)
        stream = _wrap_stream(
            harness.runner.execute(req.payload, req.ctx),
            harness.runner,
            req,
            harness.memory,
            harness.clock,
            NullMetricsSink(),
            release=release,
        )
        # Exactly `_tick`'s abandon branch: nobody is waiting on the future, so the stream
        # is closed un-started and the dispatcher releases instead of the generator.
        await stream.aclose()  # type: ignore[attr-defined]
        await release()

        assert registry.active_sequences(str(req.alias)) == 0, (
            f"request {index}: the concurrency slot was not returned"
        )

    await _assert_nothing_outstanding(harness, "never-started")
    assert await harness.memory.sweep_expired() == 0, "the sweeper had to clean up after us"


# -- the same property, driven through the real `_tick` ---------------------------------
#
# Everything above calls `_wrap_stream` and the release directly, which proves the release
# works but not that the dispatcher fires it. That gap is not hypothetical: deleting
# `_tick`'s release branch leaves every test above green. So this drives the real
# `SchedulerLoop._tick` and lets it decide.


class _OneShotQueue:
    """Hands the loop a fixed batch on the first tick, nothing after."""

    def __init__(self, reqs: tuple[ScheduledRequest, ...]) -> None:
        self._reqs = reqs

    async def offer(self, req: ScheduledRequest) -> None:
        raise NotImplementedError  # pragma: no cover — the loop only ever takes

    async def take(self, budget: object) -> tuple[ScheduledRequest, ...]:  # noqa: ARG002
        reqs, self._reqs = self._reqs, ()
        return reqs

    def depth(self, queue: object) -> int:  # noqa: ARG002 — Protocol shape
        return len(self._reqs)


class _FixedRouter:
    def __init__(self, handle: RunnerHandle) -> None:
        self._handle = handle

    async def resolve(self, alias: object, needs: object) -> Ok:  # noqa: ARG002 — Protocol shape
        return Ok(self._handle)


class _GenerateDispatcher:
    def dispatch(self, runner, req, ctx) -> AsyncIterator[object]:  # noqa: ANN001 — Protocol shape
        return runner.execute(req, ctx)


async def test_tick_returns_the_slot_when_the_route_already_gave_up() -> None:
    """The real failure, end to end: a route cancelled while the scheduler dispatched.

    `_tick` commits the slot before it can know whether anyone is still waiting, and by the
    time `complete()` runs the future may already be cancelled. Nothing will iterate that
    stream, so its `finally` never runs. `_tick` has to notice and release, and with
    max_concurrent_sequences=1 the consequence of not noticing is total: the alias is held
    at capacity for the life of the process and `_deferred` has no expiry to break it.
    """
    harness = await _harness(chunks=8)
    registry = CompletionRegistry()
    handle = RunnerHandle(
        digest=DIGEST,  # type: ignore[arg-type]
        runner=harness.runner,
        fence=1,
        max_concurrent_sequences=1,
    )

    req = await _admit(harness, 0, session_id=None)
    alias = str(req.alias)

    # The route registered and then went away — exactly what an aborted SSE response does.
    future = registry.register(req.ctx.request_id, alias)
    future.cancel()

    loop = SchedulerLoop(
        queues=_OneShotQueue((req,)),  # type: ignore[arg-type]
        router=_FixedRouter(handle),  # type: ignore[arg-type]
        memory=harness.memory,
        clock=harness.clock,
        metrics=NullMetricsSink(),
        completions=registry,
        tick_interval_ms=Millis(1),
        budget=DispatchBudget(
            max_requests=8, max_prefill_tokens=Tokens(4096), max_cost=Cost(4096)
        ),
        dispatchers=DispatchRegistry({ExecuteKind.GENERATE: _GenerateDispatcher()}),  # type: ignore[dict-item]
    )

    await loop._tick()

    assert registry.active_sequences(alias) == 0, (
        "the slot was never returned; this alias can no longer dispatch"
    )
    await _assert_nothing_outstanding(harness, "tick-abandoned")


async def test_tick_does_not_release_a_stream_the_route_is_still_reading() -> None:
    """The other direction: a live consumer must keep its slot until the stream ends.

    Releasing eagerly on every dispatch would make both tests above pass while letting the
    loop dispatch past `max_concurrent_sequences`, which is the bug this accounting exists
    to prevent.
    """
    harness = await _harness(chunks=8)
    registry = CompletionRegistry()
    handle = RunnerHandle(
        digest=DIGEST,  # type: ignore[arg-type]
        runner=harness.runner,
        fence=1,
        max_concurrent_sequences=1,
    )

    req = await _admit(harness, 0, session_id=None)
    alias = str(req.alias)
    future = registry.register(req.ctx.request_id, alias)

    loop = SchedulerLoop(
        queues=_OneShotQueue((req,)),  # type: ignore[arg-type]
        router=_FixedRouter(handle),  # type: ignore[arg-type]
        memory=harness.memory,
        clock=harness.clock,
        metrics=NullMetricsSink(),
        completions=registry,
        tick_interval_ms=Millis(1),
        budget=DispatchBudget(
            max_requests=8, max_prefill_tokens=Tokens(4096), max_cost=Cost(4096)
        ),
        dispatchers=DispatchRegistry({ExecuteKind.GENERATE: _GenerateDispatcher()}),  # type: ignore[dict-item]
    )

    await loop._tick()

    stream = await future
    assert registry.active_sequences(alias) == 1, "a slot must be held while the stream is live"
    async for _ in stream:
        pass
    assert registry.active_sequences(alias) == 0, "and given back when it ends"
    await _assert_nothing_outstanding(harness, "tick-consumed")
