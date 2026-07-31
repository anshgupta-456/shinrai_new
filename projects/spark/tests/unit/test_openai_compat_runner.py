"""``OpenAICompatRunner`` against the shared conformance suite, plus the transport contract.

**The suite is the whole point.** This runner exists to drive a real inference engine, and the
thing that makes it a runner is not that it opens a socket — it is that it satisfies the same 19
checks ``EngineRunner`` does. *A behaviour that is not conformance-tested is not part of the
ABI*, and a second implementation is exactly where an ABI quietly grows a second meaning.

Not marked ``gpu``: it needs no device. That is the design working — every decision rule lives
in the runner and only the socket leaf lives behind ``EngineTransport``, so the logic runs on
every commit and the untestable surface is one small file.

The tests after the suite cover what the suite cannot see, because the suite knows nothing about
transports: that a refusing transport becomes one ``LoadError``, that argv actually reaches the
process boundary, that an over-producing engine is clamped rather than trusted, and that no
generation is ever abandoned without being closed.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

import pytest
from spark_engine.openai_compat import OpenAICompatRunner, RunnerProfile

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import Clock, SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import Err, unwrap
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
    LoadFailure,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.plugins.conformance import CHECKS, Subject, run_conformance
from tests.fixtures import transports

DIGEST: Final = ModelDigest("sha256:" + "b" * 64)
MEASURED: Final = Bytes(4 * 1024**3)
"""What the fake transport reports from `start`. Also the subject's declared bytes, so the
conformance drift check compares a measurement against a declaration that agrees with it."""

KV_CAPACITY: Final = Bytes(8 * 1024**3)

DESCRIPTION: Final = RunnerDescription(
    abi_version=ABI_VERSION,
    digest=DIGEST,
    runner_kind="llamacpp",
    modalities=frozenset({Modality.TEXT}),
    max_context_tokens=Tokens(8192),
    supports_streaming=True,
    supports_cancellation=True,
)


def _profile() -> RunnerProfile:
    return RunnerProfile(
        description=DESCRIPTION,
        kv_spec=KVTerms.anchor(),
        kv_capacity=KV_CAPACITY,
    )


def _runner(
    transport: object,
    clock: Clock | None = None,
) -> OpenAICompatRunner:
    return OpenAICompatRunner(
        _profile(),
        transport,  # type: ignore[arg-type]  # the fakes satisfy EngineTransport structurally
        clock if clock is not None else SystemClock(),
        TwoTermKVCostModel(),
    )


def _load_profile(*, digest: ModelDigest = DIGEST) -> LoadProfile:
    return LoadProfile(
        digest=digest,
        max_context_tokens=Tokens(8192),
        kv_pool_bytes=KV_CAPACITY,
        lease=LeaseId("lease-1"),
        fence=1,
        engine_args=("llama-server", "-m", "/models/x.gguf", "-fa", "on"),
    )


def _request(clock: Clock, *, max_output: int = 8) -> tuple[ExecuteRequest, RequestContext]:
    ctx = RequestContext(
        request_id=RequestId("req-1"),
        tenant=TenantId("desktop-a"),
        session=SessionId("ses-1"),
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, Millis(30_000)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )
    req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=DIGEST,
        session=SessionId("ses-1"),
        prompt="hello",
        est_prompt_tokens=Tokens(8),
        max_output_tokens=Tokens(max_output),
    )
    return req, ctx


# -- the contract ---------------------------------------------------------------------------


async def test_the_runner_passes_the_whole_conformance_suite() -> None:
    """All 19 checks, against the same suite `EngineRunner` runs.

    A fresh runner and a fresh transport per build: `load_is_idempotent` and
    `load_refuses_a_foreign_digest` each need load state they own, and a shared transport would
    let one check's `start` satisfy another's.
    """
    clock = SystemClock()

    async def build() -> object:
        return _runner(transports.FakeTransport(measured_bytes=MEASURED), clock)

    report = await run_conformance(
        Subject(
            name="OpenAICompatRunner",
            build=build,  # type: ignore[arg-type]  # Subject.build is a runner factory
            declares=DESCRIPTION,
            declared_bytes=MEASURED,
            kv_pool_bytes=KV_CAPACITY,
            clock=clock,
        )
    )

    assert report.passed, report.summary()
    assert len(report.results) == len(CHECKS), "the suite must run in full, not in part"


# -- what the suite cannot see: the transport boundary --------------------------------------


async def test_the_resolved_argv_reaches_the_process_boundary() -> None:
    """`LoadProfile.engine_args` is resolved from the manifest and gated against
    `forbidden_flags` before it ever gets here. Asserting it arrives intact is what makes that
    whole chain load-bearing — a runner that ignored argv would render the gate decorative."""
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = _runner(transport)

    unwrap(await runner.load(_load_profile()))

    assert transport.started_with == ("llama-server", "-m", "/models/x.gguf", "-fa", "on")


async def test_a_transport_that_refuses_becomes_one_load_error() -> None:
    """Any transport failure is one refusal, never an exception.

    A spawn error, a timeout, a refused connection — the contract `load` owes its caller is a
    `LoadResult` or a `LoadError`. An exception escaping would take down the engine process
    because a manifest named a binary that is not there.
    """
    runner = _runner(transports.RefusingTransport())

    outcome = await runner.load(_load_profile())

    assert isinstance(outcome, Err)
    assert outcome.error.failure is LoadFailure.INTERNAL
    assert outcome.error.code == "OSError"


async def test_a_transport_that_measures_nothing_is_refused() -> None:
    """Zero bytes means nothing was loaded. Publishing that model would tell the ledger its
    footprint is free."""
    outcome = await _runner(transports.UnmeasuringTransport()).load(_load_profile())

    assert isinstance(outcome, Err)
    assert outcome.error.code == "nothing_measured"


async def test_the_digest_is_checked_before_the_transport_is_touched() -> None:
    """Booting a process to discover something a string comparison already knew would spend
    seconds and gigabytes. The refusal must cost nothing."""
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = _runner(transport)

    outcome = await runner.load(_load_profile(digest=ModelDigest("sha256:" + "f" * 64)))

    assert isinstance(outcome, Err)
    assert transport.starts == 0, "a foreign digest must not start an engine"


async def test_load_is_idempotent_without_restarting_the_engine() -> None:
    """A retried load must not re-measure, and must not boot a second process."""
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = _runner(transport)

    first = unwrap(await runner.load(_load_profile()))
    second = unwrap(await runner.load(_load_profile()))

    assert first.actual_bytes == second.actual_bytes
    assert transport.starts == 1


# -- what the suite cannot see: trusting the engine ----------------------------------------


async def test_an_over_producing_engine_is_clamped_not_trusted() -> None:
    """The dangerous transport, and the reason the ceiling is enforced here.

    KV was reserved for the admitted length, so tokens beyond it are memory nobody granted —
    the same defect as under-declaring weights, arriving one sequence at a time. The engine
    offers 1000 tokens a piece against a ceiling of 8.
    """
    clock = SystemClock()
    runner = _runner(transports.OverProducingTransport(measured_bytes=MEASURED), clock)
    unwrap(await runner.load(_load_profile()))
    req, ctx = _request(clock, max_output=8)

    chunks = [chunk async for chunk in runner.execute(req, ctx)]

    assert sum(int(chunk.tokens) for chunk in chunks) == 8
    assert chunks[-1].finish is FinishReason.LENGTH


async def test_a_stream_that_never_ends_is_ended_by_the_ceiling() -> None:
    """Proof that the runner, not the engine, terminates a generation. Without the ceiling this
    transport would stream forever."""
    clock = SystemClock()
    transport = transports.NeverEndingTransport(measured_bytes=MEASURED)
    runner = _runner(transport, clock)
    unwrap(await runner.load(_load_profile()))
    req, ctx = _request(clock, max_output=3)

    chunks = [chunk async for chunk in runner.execute(req, ctx)]

    assert sum(int(chunk.tokens) for chunk in chunks) == 3
    assert chunks[-1].finish is FinishReason.LENGTH
    assert transport.streams_closed == 1, "an unbounded generation was left running"


async def test_an_engine_stop_is_reported_as_stop_not_length() -> None:
    """`STOP` means the model finished; `LENGTH` means we cut it off. A client deciding whether
    to offer "continue" reads exactly this, so conflating them breaks that flow silently."""
    clock = SystemClock()
    runner = _runner(transports.FakeTransport(measured_bytes=MEASURED), clock)
    unwrap(await runner.load(_load_profile()))
    # Five scripted pieces, a ceiling of fifty: the engine stops first.
    req, ctx = _request(clock, max_output=50)

    chunks = [chunk async for chunk in runner.execute(req, ctx)]

    assert chunks[-1].finish is FinishReason.STOP
    assert sum(int(chunk.tokens) for chunk in chunks) == 5


async def test_a_stream_that_just_ends_still_terminates_cleanly() -> None:
    """An engine whose stream stops without signalling — a closed connection, a truncated
    upstream — must not hang the runner or produce a stream with no finish reason."""
    clock = SystemClock()
    runner = _runner(
        transports.FakeTransport(measured_bytes=MEASURED, stop_at_end=False),
        clock,
    )
    unwrap(await runner.load(_load_profile()))
    req, ctx = _request(clock, max_output=50)

    chunks = [chunk async for chunk in runner.execute(req, ctx)]

    finished = [chunk for chunk in chunks if chunk.finish is not None]
    assert len(finished) == 1
    assert chunks[-1].finish is FinishReason.STOP


# -- what the suite cannot see: closing an abandoned generation -----------------------------


async def test_every_generation_is_closed_even_when_cancelled_mid_stream() -> None:
    """The leak assertion. An abandoned generation the runner never closed is a decode slot the
    engine keeps spending on an answer with no recipient — which is the exact failure the ABI's
    cancellation contract exists to prevent, one layer down."""
    clock = SystemClock()
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = _runner(transport, clock)
    unwrap(await runner.load(_load_profile()))
    req, ctx = _request(clock, max_output=50)

    stream = runner.execute(req, ctx)
    assert await anext(aiter(stream)) is not None
    ctx.cancel.cancel(CancelReason.CLIENT_GONE)
    tail = [chunk async for chunk in stream]

    assert tail[-1].finish is FinishReason.CANCELLED
    assert transport.streams_opened == transport.streams_closed == 1


async def test_the_consumer_walking_away_closes_the_generation() -> None:
    """Nobody called cancel and nobody drained the stream — the client simply left. The
    generator's `finally` is what has to notice, because no explicit signal ever arrives."""
    clock = SystemClock()
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = _runner(transport, clock)
    unwrap(await runner.load(_load_profile()))
    req, ctx = _request(clock, max_output=50)

    stream = runner.execute(req, ctx)
    await anext(aiter(stream))
    await stream.aclose()  # type: ignore[attr-defined]  # the ABI returns an async generator

    assert transport.streams_closed == 1


async def test_a_pool_that_cannot_fit_the_sequence_errors_without_starting_a_stream() -> None:
    """Refused on price, before the engine is asked to do anything.

    The runner prices through the injected cost model — the same arithmetic admission reserved
    against — so a sequence that does not fit is an ERROR chunk rather than an allocation the
    engine discovers it cannot honour.
    """
    clock = SystemClock()
    transport = transports.FakeTransport(measured_bytes=MEASURED)
    runner = OpenAICompatRunner(
        RunnerProfile(
            description=DESCRIPTION,
            kv_spec=KVTerms.anchor(),
            kv_capacity=Bytes(1),  # smaller than any real sequence
        ),
        transport,  # type: ignore[arg-type]
        clock,
        TwoTermKVCostModel(),
    )
    unwrap(await runner.load(replace(_load_profile(), kv_pool_bytes=Bytes(1))))
    req, ctx = _request(clock)

    chunks = [chunk async for chunk in runner.execute(req, ctx)]

    assert len(chunks) == 1
    assert chunks[0].finish is FinishReason.ERROR
    assert transport.streams_opened == 0


async def test_execute_before_load_is_a_protocol_violation() -> None:
    """A caller bug, not a runtime condition. Raised rather than reported as an ERROR chunk,
    because a finish reason would let the mistake look like a normal empty answer."""
    clock = SystemClock()
    runner = _runner(transports.FakeTransport(measured_bytes=MEASURED), clock)
    req, ctx = _request(clock)

    with pytest.raises(Exception, match="execute\\(\\) before load\\(\\)"):
        [chunk async for chunk in runner.execute(req, ctx)]
