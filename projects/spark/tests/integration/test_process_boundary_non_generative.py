"""EMBED, RERANK and OCR across the process boundary — the other three ABI surfaces.

``test_process_boundary.py`` runs the 19-check generation suite against ``RemoteRunnerProxy``
and asserts the boundary is a deployment detail rather than an architectural one. That claim
covered exactly one kind. Three more shipped after it, each with its own profile, and none of
them had ever crossed a socket in a test — while ``plugins/conformance.py`` states the whole
reason the suite lives in ``src`` is that *"the same suite can be run against a remote runner…
the one shared suite is what stops two transports from quietly diverging."*

They had diverged. Writing this file found it:

* **Cancellation was not observed for one-shot EMBED and RERANK over the wire.** The engine
  builds its own ``RequestContext`` with a fresh ``CancelToken``; cancellation travels as a
  CANCEL frame, which only a *streaming* call is around long enough to receive. So a
  pre-cancelled embedding arrived on the far side looking live and was computed, charged and
  returned, where every in-process runner raises. Fixed in ``RemoteRunnerProxy``.
* **``LOAD`` could not reach a pre-bound runner at all**, which is what had kept even the
  generation suite from running here. Fixed in ``spark_engine.ipc.server``.

Everything runs on a machine with no GPU. Only the device is absent: the framing, correlation,
cancellation and error paths are the production ones, and the runners are the real
``EmbeddingRunner``, ``RerankRunner`` and ``OcrRunner`` behind fake transports.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import pytest
from spark_engine.embedding import EmbeddingProfile, EmbeddingRunner
from spark_engine.ocr import OcrProfile, OcrRunner
from spark_engine.rerank import RerankProfile, RerankRunner

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.errors import RequestCancelledError
from spark.common.ids import ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import is_err
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    ExecuteRequest,
    LoadProfile,
    Modality,
    ModelRunner,
    RunnerDescription,
    Score,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms
from spark.plugins.adapters.remote import RemoteRunnerProxy
from spark.plugins.conformance import (
    EMBED_PROFILE,
    OCR_PROFILE,
    RERANK_PROFILE,
    Check,
    Subject,
    run_conformance,
)
from tests.fixtures.engine import FakeEngine, start_fake_engine

WEIGHTS: Final = Bytes(1_157_671_200)
TERMS: Final = KVTerms(kv_bytes_per_token=Bytes(512), kv_seq_const_bytes=Bytes(33_554_432))
KV_CAPACITY: Final = Bytes(1 << 30)

EMBED_DIGEST: Final = ModelDigest("sha256:" + "e" * 64)
RERANK_DIGEST: Final = ModelDigest("sha256:" + "r" * 64)
OCR_DIGEST: Final = ModelDigest("sha256:" + "0c" * 32)

DIMENSIONS: Final = 8


def _description(
    digest: ModelDigest, kind: str, modalities: frozenset[Modality]
) -> RunnerDescription:
    return RunnerDescription(
        abi_version=ABI_VERSION,
        digest=digest,
        runner_kind=kind,
        modalities=modalities,
        max_context_tokens=Tokens(8192),
        # None of the three streams: each produces its result whole in one forward pass.
        supports_streaming=False,
        supports_cancellation=True,
    )


EMBED_DESCRIPTION: Final = _description(
    EMBED_DIGEST, "embeddings", frozenset({Modality.TEXT, Modality.EMBEDDING})
)
RERANK_DESCRIPTION: Final = _description(
    RERANK_DIGEST, "rerank", frozenset({Modality.TEXT, Modality.RERANK})
)
OCR_DESCRIPTION: Final = _description(OCR_DIGEST, "ocr", frozenset({Modality.TEXT}))


# -- transports. Deterministic and input-dependent, so a failure is the wire's ------------------


class _EmbedTransport:
    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return WEIGHTS

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(float(i) for i in range(DIMENSIONS)) for _ in texts)

    async def aclose(self) -> None:
        return None


class _RerankTransport:
    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return WEIGHTS

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def rerank(self, query: str, passages: tuple[str, ...]) -> tuple[Score, ...]:
        del query
        return tuple(Score(index=i, score=float(len(p))) for i, p in enumerate(passages))

    async def aclose(self) -> None:
        return None


class _OcrTransport:
    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return WEIGHTS

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def ocr(self, document: str, *, max_tokens: int = 64) -> str:
        del max_tokens
        # Input-dependent, because `ocr_output_depends_on_the_input` must be able to fail.
        return f"ocr chars={len(document)} head={document[:16]}"

    async def aclose(self) -> None:
        return None


def _embedding_runner() -> EmbeddingRunner:
    return EmbeddingRunner(
        EmbeddingProfile(description=EMBED_DESCRIPTION, kv_spec=TERMS, kv_capacity=KV_CAPACITY),
        _EmbedTransport(),
        BatchWorkingSetCostModel(),
    )


def _rerank_runner() -> RerankRunner:
    return RerankRunner(
        RerankProfile(description=RERANK_DESCRIPTION, kv_spec=TERMS, kv_capacity=KV_CAPACITY),
        _RerankTransport(),
        BatchWorkingSetCostModel(),
    )


def _ocr_runner() -> OcrRunner:
    return OcrRunner(
        OcrProfile(description=OCR_DESCRIPTION, kv_spec=TERMS, kv_capacity=KV_CAPACITY),
        _OcrTransport(),
        BatchWorkingSetCostModel(),
        SystemClock(),
    )


# -- the harness --------------------------------------------------------------------------------


async def _run_over_the_socket(
    *,
    name: str,
    make_runner: Callable[[], ModelRunner],
    digest: ModelDigest,
    description: RunnerDescription,
    kind: ExecuteKind,
    profile: tuple[Check, ...],
) -> None:
    """Run one profile against its runner, reached only through a real socket.

    A **fresh engine per subject build**, for the reason the generation suite needs one:
    ``load_is_idempotent`` and ``load_refuses_a_foreign_digest`` each need a runner whose load
    state they own, and a shared one would make the result depend on check order.
    """
    clock = SystemClock()
    engines: list[FakeEngine] = []

    async def build() -> RemoteRunnerProxy:
        running = await start_fake_engine(runner=make_runner(), clock=clock)
        engines.append(running)
        return RemoteRunnerProxy(running.channel, digest, clock, call_timeout=Millis(10_000))

    try:
        report = await run_conformance(
            Subject(
                name=name,
                build=build,
                declares=description,
                declared_bytes=WEIGHTS,
                kind=kind,
                clock=clock,
            ),
            profile,
        )
    finally:
        for running in engines:
            await running.aclose()

    assert report.passed, report.summary()
    assert len(report.results) == len(profile)


# -- the three profiles, over the socket ---------------------------------------------------------


@pytest.mark.conformance
async def test_the_remote_proxy_passes_the_embed_profile() -> None:
    """The embedding ABI is the same whether the runner is in-process or across a socket."""
    await _run_over_the_socket(
        name="remote-embedding",
        make_runner=_embedding_runner,
        digest=EMBED_DIGEST,
        description=EMBED_DESCRIPTION,
        kind=ExecuteKind.EMBED,
        profile=EMBED_PROFILE,
    )


@pytest.mark.conformance
async def test_the_remote_proxy_passes_the_rerank_profile() -> None:
    """Reranking's wire path carries `passages` out and index-aligned `Score`s back.

    Both directions matter and neither was covered. The `tokens` field of the RESULT frame was
    omitted entirely at one point and only a live H200 smoke caught it; a profile running here
    would have caught it on a laptop.
    """
    await _run_over_the_socket(
        name="remote-rerank",
        make_runner=_rerank_runner,
        digest=RERANK_DIGEST,
        description=RERANK_DESCRIPTION,
        kind=ExecuteKind.RERANK,
        profile=RERANK_PROFILE,
    )


@pytest.mark.conformance
async def test_the_remote_proxy_passes_the_ocr_profile() -> None:
    """OCR crosses as CHUNK frames, because it returns text through ``execute``.

    So this also asserts that the terminal reason — CANCELLED and DEADLINE included — survives
    the trip, which is the part of ``Chunk``'s contract the runner was found not to keep.
    """
    await _run_over_the_socket(
        name="remote-ocr",
        make_runner=_ocr_runner,
        digest=OCR_DIGEST,
        description=OCR_DESCRIPTION,
        kind=ExecuteKind.OCR,
        profile=OCR_PROFILE,
    )


# -- the regressions this file was written to pin -------------------------------------------------


async def test_a_pre_cancelled_embedding_sends_no_frame() -> None:
    """**The defect this file found.**

    Asserted directly as well as through the profile, because the profile only requires *some*
    exception — and "the engine answered and the proxy then complained" would satisfy that while
    still having spent a round trip and computed an embedding for nobody. What must be true is
    that nothing was sent.
    """
    clock = SystemClock()
    running = await start_fake_engine(runner=_embedding_runner(), clock=clock)
    try:
        proxy = RemoteRunnerProxy(running.channel, EMBED_DIGEST, clock)
        token = CancelToken()
        token.cancel(CancelReason.CLIENT_GONE)
        ctx = RequestContext(
            request_id=RequestId("req-cancelled"),
            tenant=TenantId("t"),
            session=SessionId("s"),
            workload=WorkloadClass.INTERACTIVE,
            deadline=Deadline.after(clock, Millis(10_000)),
            received_at_ns=Nanos(clock.now_ns()),
            cancel=token,
        )
        req = ExecuteRequest(
            kind=ExecuteKind.EMBED,
            model=EMBED_DIGEST,
            session=SessionId("s"),
            prompt="never encoded",
            est_prompt_tokens=Tokens(8),
            max_output_tokens=Tokens(0),
        )

        with pytest.raises(RequestCancelledError):
            await proxy.embed(req, ctx)

        # Nothing was charged, which is the proof the far side never ran the forward pass.
        assert int((await proxy.stats()).kv_bytes_used) == 0
    finally:
        await running.aclose()


async def test_a_load_the_runner_refuses_does_not_strand_the_pre_bound_entry() -> None:
    """A foreign digest must not re-file the resident runner under a model it rejected.

    The pre-bound runner lives under ``""`` until a LOAD names a digest it accepts. Re-keying it
    on the way *in* would move it to the foreign digest on a refusal, leaving the handler
    claiming to serve a model it does not and stranding the entry every other frame kind
    resolves by. Asserted by showing DESCRIBE still works afterwards.
    """
    clock = SystemClock()
    running = await start_fake_engine(runner=_embedding_runner(), clock=clock)
    try:
        foreign = ModelDigest("sha256:" + "ff" * 32)
        proxy = RemoteRunnerProxy(running.channel, foreign, clock, call_timeout=Millis(10_000))

        refused = await proxy.load(
            LoadProfile(
                digest=foreign,
                max_context_tokens=Tokens(8192),
                kv_pool_bytes=KV_CAPACITY,
                lease="weights",  # type: ignore[arg-type]
                fence=1,
            )
        )
        assert is_err(refused), "a runner must not load a digest it was not built for"

        # The runner is still resolvable, and still says what it always said.
        described = await RemoteRunnerProxy(
            running.channel, EMBED_DIGEST, clock, call_timeout=Millis(10_000)
        ).describe()
        assert described.digest == EMBED_DIGEST
    finally:
        await running.aclose()
