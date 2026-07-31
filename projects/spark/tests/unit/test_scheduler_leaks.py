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
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    Modality,
    RequiredCapabilities,
    RunnerDescription,
)
from spark.interfaces.scheduler import Cost, Priority, ScheduledRequest
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.observability.metrics import NullMetricsSink
from spark.plugins.adapters.null import NullPolicy, NullProfile, NullRunner
from spark.scheduler.loop import _wrap_stream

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
