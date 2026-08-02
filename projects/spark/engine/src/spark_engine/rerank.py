"""``RerankRunner``: the second runner that does not generate.

A **peer** of ``EmbeddingRunner``, not a variant of it. The ABI is the seam, exactly as it is
between that runner and the simulator — which is what makes this milestone a demonstration rather
than a special case. Nothing above this file knows a reranking model exists: the manager sees a
``ModelRunner``, admission sees a ``KVSpec`` and a cost model, residency sees a declared class.

## What is reranking-specific, and it is only what is in this file

The runtime learns about this model through five declarations and no code:

* ``ExecuteKind.RERANK`` — frozen vocabulary since ABI v3, given its first producer here
* ``Modality.RERANK`` — likewise
* ``resources.cost_model: batch_working_set`` — resolved by registry lookup, never a branch
* ``policy.residency_class: auxiliary`` — declared, so nothing infers it
* ``runtime.runner`` — selects the transport at the composition root

If anything outside this file, its transport, and its manifest has to know what a reranker is,
the generalisation failed and this is the milestone that says so.

## Why ``execute`` and ``embed`` refuse

A reranking runner cannot stream and does not produce vectors. ``execute`` returns
``AsyncIterator[Chunk]``, and a ``Chunk`` carries ``text``, ``tokens`` and ``finish`` — none of
which describes a relevance score. Likewise ``embed`` returns ``EmbeddingResult`` with vectors.
Rather than returning empty or shaped lies, both refuse, and the work happens in :meth:`rerank`,
which returns :class:`RerankResult`. That split is the ABI v3 evolution.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Final, Protocol

from spark.common.context import RequestContext
from spark.common.errors import ProtocolViolationError
from spark.common.ids import SessionId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis
from spark.interfaces.memory import KVCostModel, KVSpec
from spark.interfaces.runner import (
    Chunk,
    EmbeddingResult,
    ExecuteKind,
    ExecuteRequest,
    LoadError,
    LoadFailure,
    LoadProfile,
    LoadResult,
    ModelRunner,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
    Score,
)
from spark.observability.logging import get_logger

COMPONENT: Final = "spark_engine.rerank"


class RerankTransport(Protocol):
    async def start(self, argv: tuple[str, ...]) -> Bytes: ...

    async def warmup(self, prompts: int) -> None: ...

    async def rerank(self, query: str, passages: tuple[str, ...]) -> tuple[Score, ...]: ...

    async def aclose(self) -> None: ...


@dataclass(frozen=True, slots=True)
class RerankProfile:
    description: RunnerDescription
    kv_spec: KVSpec
    kv_capacity: Bytes

    def __post_init__(self) -> None:
        if self.kv_capacity <= 0:
            raise ProtocolViolationError("kv_capacity must be positive")


class RerankRunner:
    def __init__(
        self,
        profile: RerankProfile,
        transport: RerankTransport,
        cost: KVCostModel,
        logger: Any | None = None,
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._cost = cost
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._loaded = False
        self._held: dict[SessionId, Bytes] = {}
        self._measured: Bytes = Bytes(0)

    async def describe(self) -> RunnerDescription:
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        if profile.digest != self._profile.description.digest:
            return Err(
                LoadError(
                    failure=LoadFailure.MANIFEST_MISMATCH,
                    code="digest_mismatch",
                )
            )
        if self._loaded:
            return Ok(
                LoadResult(
                    description=self._profile.description,
                    actual_bytes=self._measured,
                    load_ms=Millis(0),
                )
            )

        try:
            measured = await self._transport.start(profile.engine_args)
        except Exception as exc:
            self._log.error("engine_load_failed", component=COMPONENT, detail=str(exc))
            return Err(LoadError(failure=LoadFailure.INTERNAL, code=type(exc).__name__))

        self._measured = measured
        self._loaded = True
        return Ok(
            LoadResult(
                description=self._profile.description,
                actual_bytes=measured,
                load_ms=Millis(0),
            )
        )

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        del req, ctx
        raise ProtocolViolationError(
            "this runner reranks; use rerank(). A reranking is not a streamed text increment"
        )

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        del req, ctx
        raise ProtocolViolationError("this runner reranks; use rerank()")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        if not self._loaded:
            raise ProtocolViolationError("rerank() before load(): the runner holds no weights")
        if req.kind is not ExecuteKind.RERANK:
            raise ProtocolViolationError(f"this runner serves RERANK, not {req.kind.value}")
        ctx.cancel.raise_if_cancelled()

        if not req.passages:
            raise ProtocolViolationError("rerank() requires non-empty passages")

        scores = await self._transport.rerank(req.prompt, req.passages)
        if len(scores) != len(req.passages):
            # Asserted HERE and not only in the transport, which is the same placement decision
            # `EmbeddingRunner` made for its dimension check. `RerankTransport` is a public seam:
            # `SubprocessRerankTransport` validates the count against `expected_count`, but any
            # other implementation is trusted by this line alone.
            #
            # It is also the likeliest real misconfiguration rather than an exotic one. Reranking
            # servers answer sorted by relevance and several truncate to a `top_n`, so a short
            # answer is the *expected* shape of a wrong flag — and attaching a score to the wrong
            # passage has no symptom until a user reads an answer grounded in the wrong document.
            raise ProtocolViolationError(
                f"engine scored {len(scores)} of {len(req.passages)} passages; "
                "every candidate must be scored or the ranking describes a different set"
            )

        self._held[req.session] = self._cost.sequence_bytes(
            self._profile.kv_spec, req.est_prompt_tokens
        )
        return RerankResult(scores=scores, tokens=req.est_prompt_tokens)

    async def warmup(self, prompts: int) -> None:
        await self._transport.warmup(prompts)

    async def release(self, session: SessionId) -> ReleaseReceipt:
        freed = self._held.pop(session, Bytes(0))
        return ReleaseReceipt(session=session, freed_bytes=freed, zeroized=True, released_at_ns=0)

    async def stats(self) -> RunnerStats:
        used = Bytes(sum(int(value) for value in self._held.values()))
        return RunnerStats(
            kv_bytes_used=used,
            kv_bytes_capacity=self._profile.kv_capacity,
            active_sequences=len(self._held),
            batch_width=len(self._held),
            step_latency_ms=Millis(0),
            bandwidth_bytes_per_step=Bytes(max(1, int(used))),
        )

    async def aclose(self) -> None:
        self._loaded = False
        self._held.clear()
        await self._transport.aclose()


_: type[ModelRunner] = RerankRunner

__all__ = ["RerankProfile", "RerankRunner", "RerankTransport"]
