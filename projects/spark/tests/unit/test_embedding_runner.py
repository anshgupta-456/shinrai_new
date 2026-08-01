"""S3-M7 — the first runner that does not generate.

The subject is not "does embedding work". It is **does the plane host a kind it was not built
for, through the abstractions it already had**. So these tests assert the runner's contract and
its refusals; `tests/architecture/test_embedding_is_not_special_cased.py` asserts that nothing
above it had to learn what an embedding is.
"""

from __future__ import annotations

import pytest
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.errors import ProtocolViolationError, RequestCancelledError
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import Err, Ok
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    Modality,
    RunnerDescription,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms

pytestmark = pytest.mark.asyncio

DIGEST = ModelDigest("sha256:" + "e" * 64)
DIMENSIONS = 4
TERMS = KVTerms(kv_bytes_per_token=Bytes(512), kv_seq_const_bytes=Bytes(33_554_432))


class FakeTransport:
    """An embedding engine that is entirely dictated. Records what it was asked."""

    def __init__(self, *, dimensions: int = DIMENSIONS, fail_start: bool = False) -> None:
        self.dimensions = dimensions
        self.fail_start = fail_start
        self.warmups = 0
        self.embedded: list[tuple[str, ...]] = []
        self.closed = False

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        if self.fail_start:
            raise RuntimeError("engine refused to start")
        return Bytes(2_200_000_000)

    async def warmup(self, prompts: int) -> None:
        self.warmups += prompts

    async def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.embedded.append(texts)
        return tuple(tuple(float(i) for i in range(self.dimensions)) for _ in texts)

    async def aclose(self) -> None:
        self.closed = True


def _runner(transport: FakeTransport | None = None) -> tuple[EmbeddingRunner, FakeTransport]:
    tp = transport if transport is not None else FakeTransport()
    profile = EmbeddingProfile(
        description=RunnerDescription(
            abi_version=ABI_VERSION,
            digest=DIGEST,
            runner_kind="custom",
            modalities=frozenset({Modality.TEXT, Modality.EMBEDDING}),
            max_context_tokens=Tokens(8192),
            supports_streaming=False,
            supports_cancellation=True,
        ),
        kv_spec=TERMS,
        kv_capacity=Bytes(1 << 30),
    )
    return EmbeddingRunner(profile, tp, BatchWorkingSetCostModel()), tp


def _profile(digest: ModelDigest = DIGEST) -> LoadProfile:
    return LoadProfile(
        digest=digest,
        max_context_tokens=Tokens(8192),
        kv_pool_bytes=Bytes(1 << 30),
        lease=LeaseId("L"),
        fence=1,
        engine_args=("embed-server", "--port", "8080"),
        runner_kind="custom",
        modalities=(Modality.TEXT, Modality.EMBEDDING),
        kv_bytes_per_token=TERMS.kv_bytes_per_token,
        kv_seq_const_bytes=TERMS.kv_seq_const_bytes,
    )


def _request(text: str = "hello", session: str = "s1") -> tuple[ExecuteRequest, RequestContext]:
    clock = SystemClock()
    ctx = RequestContext(
        request_id=RequestId("r1"),
        tenant=TenantId("t1"),
        session=SessionId(session),
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, Millis(60_000)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )
    return (
        ExecuteRequest(
            kind=ExecuteKind.EMBED,
            model=DIGEST,
            session=SessionId(session),
            prompt=text,
            est_prompt_tokens=Tokens(8),
            max_output_tokens=Tokens(0),
        ),
        ctx,
    )


# -- load -----------------------------------------------------------------------------------


async def test_load_reports_a_measurement_not_the_declaration() -> None:
    runner, _ = _runner()

    outcome = await runner.load(_profile())

    assert isinstance(outcome, Ok)
    assert int(outcome.value.actual_bytes) == 2_200_000_000


async def test_load_is_idempotent_and_does_not_start_a_second_process() -> None:
    runner, transport = _runner()
    await runner.load(_profile())

    second = await runner.load(_profile())

    assert isinstance(second, Ok)
    assert transport.embedded == []


async def test_a_load_of_a_different_digest_is_refused() -> None:
    """A runner holding one model's weights cannot serve another's."""
    runner, _ = _runner()

    outcome = await runner.load(_profile(ModelDigest("sha256:" + "f" * 64)))

    assert isinstance(outcome, Err)


async def test_a_transport_that_cannot_start_becomes_a_load_failure() -> None:
    runner, _ = _runner(FakeTransport(fail_start=True))

    assert isinstance(await runner.load(_profile()), Err)


# -- inference ------------------------------------------------------------------------------


async def test_embedding_returns_one_vector_of_the_declared_dimension() -> None:
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()

    result = await runner.embed(req, ctx)

    assert result.dimensions == DIMENSIONS
    assert len(result.embeddings) == 1
    assert len(result.embeddings[0].vector) == DIMENSIONS
    assert result.embeddings[0].index == 0


async def test_a_dimension_change_mid_life_is_refused() -> None:
    """**Vectors of two widths in one index is a corruption with no symptom until someone
    searches.**

    Pinned on the first result rather than declared: no manifest field carries dimensionality,
    and inventing one to hold a number the engine already knows would be schema for its own sake.
    What must never happen is that the number *changes*.
    """
    transport = FakeTransport()
    runner, _ = _runner(transport)
    await runner.load(_profile())
    req, ctx = _request()
    await runner.embed(req, ctx)

    transport.dimensions = DIMENSIONS + 1

    with pytest.raises(ProtocolViolationError, match="dimensions"):
        await runner.embed(*_request(session="s2"))


async def test_embedding_before_load_is_refused() -> None:
    runner, _ = _runner()
    req, ctx = _request()

    with pytest.raises(ProtocolViolationError, match="before load"):
        await runner.embed(req, ctx)


async def test_a_generate_request_is_refused_by_an_embedding_runner() -> None:
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()
    wrong = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=DIGEST,
        session=req.session,
        prompt="hello",
        est_prompt_tokens=Tokens(8),
        max_output_tokens=Tokens(16),
    )

    with pytest.raises(ProtocolViolationError, match="EMBED"):
        await runner.embed(wrong, ctx)


async def test_execute_refuses_rather_than_streaming_a_text_shaped_lie() -> None:
    """`Chunk` carries `text`, `tokens` and `finish`. None describes a vector.

    Returning an empty stream would be worse: a caller receiving no chunks and no error cannot
    tell "this model does not generate" from "this prompt generated nothing".
    """
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()

    with pytest.raises(ProtocolViolationError, match="embed"):
        runner.execute(req, ctx)


async def test_a_cancelled_request_is_not_embedded() -> None:
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()
    ctx.cancel.cancel(CancelReason.CLIENT_GONE)

    with pytest.raises(RequestCancelledError):
        await runner.embed(req, ctx)


# -- accounting and cleanup ------------------------------------------------------------------


async def test_occupancy_is_priced_by_the_batch_working_set_model() -> None:
    """The runner prices with whatever cost model it was given — it does not choose one."""
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()

    await runner.embed(req, ctx)
    stats = await runner.stats()

    assert int(stats.kv_bytes_used) == 8 * 512 + 33_554_432
    assert stats.active_sequences == 1


async def test_release_frees_the_working_set_and_is_idempotent() -> None:
    runner, _ = _runner()
    await runner.load(_profile())
    req, ctx = _request()
    await runner.embed(req, ctx)

    first = await runner.release(req.session)
    second = await runner.release(req.session)

    assert int(first.freed_bytes) > 0
    assert int(second.freed_bytes) == 0, "releasing twice must not double-count"
    assert int((await runner.stats()).kv_bytes_used) == 0


async def test_releasing_an_unknown_session_frees_zero_rather_than_raising() -> None:
    """Release is called on paths that may not have admitted anything."""
    runner, _ = _runner()

    assert int((await runner.release(SessionId("never-seen"))).freed_bytes) == 0


async def test_stats_report_non_zero_bandwidth() -> None:
    """Conformance asserts it. A defaulted zero would let the field quietly become the
    implementation, which is exactly what Arch Rev C5 warned about."""
    runner, _ = _runner()
    await runner.load(_profile())

    assert int((await runner.stats()).bandwidth_bytes_per_step) > 0


async def test_warmup_is_delegated_to_the_transport() -> None:
    """The manager asks; the transport decides how. An embedding engine warms by encoding."""
    runner, transport = _runner()
    await runner.load(_profile())

    await runner.warmup(3)

    assert transport.warmups == 3


async def test_closing_shuts_the_engine_down_and_drops_occupancy() -> None:
    runner, transport = _runner()
    await runner.load(_profile())
    req, ctx = _request()
    await runner.embed(req, ctx)

    await runner.aclose()

    assert transport.closed
    assert int((await runner.stats()).kv_bytes_used) == 0
