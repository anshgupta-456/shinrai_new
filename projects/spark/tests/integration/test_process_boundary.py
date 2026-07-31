"""The process boundary, over a real socket, with the real frame handler.

The claim Phase 2 makes is that the boundary is a **deployment** detail: the same ABI, the
same contract, the same behaviour, whether the runner is in-process or across a socket. This
file is where that claim is either true or false.

``RemoteRunnerProxy`` therefore runs the **entire 19-check conformance suite** — the same
tuple ``NullRunner`` passes. *A behaviour that is not conformance-tested is not part of the
ABI*, and a behaviour that only one transport satisfies is not part of it either.

Everything here runs on a machine with no GPU. Only the device is absent; the framing,
correlation, streaming, cancellation and error paths are the production ones.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Final

import pytest

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import is_ok
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.engine import (
    MAX_FRAME_BYTES,
    EngineUnavailableError,
    Frame,
    FrameError,
    FrameKind,
)
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.plugins.adapters.null import NullPolicy, NullProfile, NullRunner
from spark.plugins.adapters.remote import RemoteRunnerProxy
from spark.plugins.conformance import CHECKS, Subject, run_conformance
from tests.fixtures.engine import FakeEngine, start_fake_engine

DIGEST: Final = ModelDigest("sha256:" + "b" * 64)
WEIGHT_BYTES: Final = Bytes(4096)

DESCRIPTION: Final = RunnerDescription(
    abi_version=ABI_VERSION,
    digest=DIGEST,
    runner_kind="null",
    modalities=frozenset({Modality.TEXT}),
    max_context_tokens=Tokens(8192),
    supports_streaming=True,
    supports_cancellation=True,
)


def _null_runner(*, response_tokens: int = 8) -> NullRunner:
    return NullRunner(
        NullProfile(
            description=DESCRIPTION,
            weight_bytes=WEIGHT_BYTES,
            kv_spec=KVTerms.anchor(),
            kv_capacity=Bytes(8 * 1024**3),
        ),
        SystemClock(),
        TwoTermKVCostModel(),
        NullPolicy(tokens_per_chunk=Tokens(1), response_tokens=Tokens(response_tokens)),
    )


@pytest.fixture
async def engine() -> AsyncIterator[FakeEngine]:
    running = await start_fake_engine(runner=_null_runner())
    try:
        yield running
    finally:
        await running.aclose()


def _ctx(clock: SystemClock, *, budget_ms: int = 30_000) -> RequestContext:
    return RequestContext(
        request_id=RequestId("req-boundary"),
        tenant=TenantId("desktop-a"),
        session=SessionId("sess-1"),
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, Millis(budget_ms)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )


def _request(*, max_output: int = 8) -> ExecuteRequest:
    return ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=DIGEST,
        session=SessionId("sess-1"),
        prompt="hello",
        est_prompt_tokens=Tokens(8),
        max_output_tokens=Tokens(max_output),
    )


# -- the conformance suite, over the socket ---------------------------------------------


@pytest.mark.conformance
async def test_the_remote_proxy_passes_the_whole_conformance_suite() -> None:
    """All 19 checks, against a runner reached over a socket.

    A fresh engine per subject build, because ``load_is_idempotent`` and
    ``load_refuses_a_foreign_digest`` both need a runner whose load state they own.
    """
    clock = SystemClock()
    engines: list[FakeEngine] = []

    async def build() -> RemoteRunnerProxy:
        running = await start_fake_engine(runner=_null_runner(), clock=clock)
        engines.append(running)
        return RemoteRunnerProxy(running.channel, DIGEST, clock, call_timeout=Millis(10_000))

    try:
        report = await run_conformance(
            Subject(
                name="remote-proxy",
                build=build,
                declares=DESCRIPTION,
                declared_bytes=WEIGHT_BYTES,
                clock=clock,
            )
        )
    finally:
        for running in engines:
            await running.aclose()

    assert report.passed, report.summary()
    assert len(report.results) == len(CHECKS)


# -- streaming and cancellation across the boundary --------------------------------------


async def test_a_stream_crosses_the_boundary_and_terminates(engine: FakeEngine) -> None:
    """The terminal chunk is the ABI's only completion signal, so it must survive the trip."""
    clock = SystemClock()
    proxy = RemoteRunnerProxy(engine.channel, DIGEST, clock)
    assert is_ok(
        await proxy.load(
            LoadProfile(
                digest=DIGEST,
                max_context_tokens=Tokens(8192),
                kv_pool_bytes=Bytes(8 * 1024**3),
                lease="weights",  # type: ignore[arg-type]
                fence=1,
                engine_args=("--example-flag",),
            )
        )
    )

    chunks = [chunk async for chunk in proxy.execute(_request(), _ctx(clock))]
    assert chunks, "the stream produced nothing"
    assert chunks[-1].finish is not None
    assert [chunk.sequence for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.finish is None for chunk in chunks[:-1])


async def test_cancelling_mid_stream_frees_the_runners_kv(engine: FakeEngine) -> None:
    """The check that matters most on this path.

    Closing the generator sends a cancel frame for that correlation; the engine applies it to
    the live generation. What is asserted is not that the stream stopped — it is that the
    **memory came back**, which is the difference between a cancel that returns a status and a
    cancel that returns bytes.
    """
    clock = SystemClock()
    proxy = RemoteRunnerProxy(engine.channel, DIGEST, clock)
    assert is_ok(
        await proxy.load(
            LoadProfile(
                digest=DIGEST,
                max_context_tokens=Tokens(8192),
                kv_pool_bytes=Bytes(8 * 1024**3),
                lease="weights",  # type: ignore[arg-type]
                fence=1,
            )
        )
    )

    ctx = _ctx(clock)
    stream = proxy.execute(_request(max_output=512), ctx)
    async for _ in stream:
        ctx.cancel.cancel(CancelReason.CLIENT_GONE)
        break
    await stream.aclose()  # type: ignore[attr-defined]

    await proxy.release(SessionId("sess-1"))
    stats = await proxy.stats()
    assert stats.active_sequences == 0
    assert stats.kv_bytes_used == 0


async def test_a_deadline_terminates_the_stream(engine: FakeEngine) -> None:
    clock = SystemClock()
    proxy = RemoteRunnerProxy(engine.channel, DIGEST, clock)
    assert is_ok(
        await proxy.load(
            LoadProfile(
                digest=DIGEST,
                max_context_tokens=Tokens(8192),
                kv_pool_bytes=Bytes(8 * 1024**3),
                lease="weights",  # type: ignore[arg-type]
                fence=1,
            )
        )
    )

    ctx = _ctx(clock, budget_ms=0)
    chunks = [chunk async for chunk in proxy.execute(_request(max_output=512), ctx)]
    assert chunks[-1].finish is FinishReason.DEADLINE


# -- framing and multiplexing ------------------------------------------------------------


async def test_concurrent_calls_do_not_cross_correlations(engine: FakeEngine) -> None:
    """One connection, many calls. A reply must reach the caller that asked for it.

    The failure this guards against is the nastiest class in a multiplexed transport: a
    response delivered to the wrong waiter, which presents as an answer that is subtly for a
    different question.
    """
    deadline = Deadline.after(SystemClock(), Millis(10_000))
    replies = await asyncio.gather(
        *(
            engine.channel.call(
                Frame(correlation=f"probe-{index}", kind=FrameKind.DESCRIBE), deadline
            )
            for index in range(24)
        )
    )
    assert [reply.correlation for reply in replies] == [f"probe-{i}" for i in range(24)]


async def test_a_frame_larger_than_the_ceiling_is_refused() -> None:
    """The length prefix is a number the peer controls. Refuse before allocating."""
    oversized = Frame(
        correlation="big", kind=FrameKind.EXECUTE, payload={"prompt": "x" * (MAX_FRAME_BYTES + 64)}
    )
    with pytest.raises(FrameError, match="exceeds"):
        oversized.encode()


# -- failure handling --------------------------------------------------------------------


async def test_a_severed_engine_raises_unavailable_not_a_denial() -> None:
    """ "The engine is gone" and "the pool is full" must not be confusable.

    A ``Denial`` means the authority considered the request and refused. This means there is no
    authority, and the correct response upstream is to fail closed rather than retry politely.
    """
    running = await start_fake_engine(runner=_null_runner())
    clock = SystemClock()
    proxy = RemoteRunnerProxy(running.channel, DIGEST, clock, call_timeout=Millis(500))

    await running.aclose()

    with pytest.raises(EngineUnavailableError):
        await proxy.describe()


async def test_release_survives_a_dead_engine() -> None:
    """Cleanup runs in a ``finally``; it must not raise when the engine has already gone.

    Otherwise one dead engine becomes a hundred logged tracebacks from generator teardown.
    """
    running = await start_fake_engine(runner=_null_runner())
    clock = SystemClock()
    proxy = RemoteRunnerProxy(running.channel, DIGEST, clock, call_timeout=Millis(500))
    await running.aclose()

    receipt = await proxy.release(SessionId("sess-1"))
    assert receipt.freed_bytes == 0
    assert receipt.zeroized is False
