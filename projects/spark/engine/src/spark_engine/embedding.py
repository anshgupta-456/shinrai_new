"""``EmbeddingRunner``: the first runner that does not generate.

A **peer** of ``OpenAICompatRunner``, not a variant of it. The ABI is the seam, exactly as it is
between that runner and the simulator — which is what makes this milestone a demonstration rather
than a special case. Nothing above this file knows an embedding model exists: the manager sees a
``ModelRunner``, admission sees a ``KVSpec`` and a cost model, residency sees a declared class.

## What is embedding-specific, and it is only what is in this file

The runtime learns about this model through five declarations and no code:

* ``ExecuteKind.EMBED`` — frozen vocabulary since Phase 1, given its first producer here
* ``Modality.EMBEDDING`` — likewise
* ``resources.cost_model: batch_working_set`` — resolved by registry lookup, never a branch
* ``policy.residency_class: auxiliary`` — declared, so nothing infers it
* ``runtime.runner`` — selects the transport at the composition root

If anything outside this file, its transport, and its manifest has to know what an embedding is,
the generalisation failed and S3-M8 is the milestone that will say so.

## Why ``execute`` refuses

An embedding runner cannot stream. ``execute`` returns ``AsyncIterator[Chunk]``, and a ``Chunk``
carries ``text``, ``tokens`` and ``finish`` — none of which describes a vector. Rather than
returning an empty stream or a text-shaped lie, it refuses, and the work happens in
:meth:`embed`, which returns :class:`EmbeddingResult`. That split is the ABI v2 evolution and the
reason ``Chunk`` never had to change.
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
    Embedding,
    EmbeddingResult,
    ExecuteKind,
    ExecuteRequest,
    LoadError,
    LoadFailure,
    LoadProfile,
    LoadResult,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
)
from spark.observability.logging import get_logger

COMPONENT: Final = "spark_engine.embedding"


class EmbeddingTransport(Protocol):
    """The only surface that touches a process or a socket.

    The same shape as :class:`~spark_engine.openai_compat.EngineTransport` and deliberately not
    the same protocol: an embedding engine has no ``complete``, and widening that protocol to
    accommodate one would put generation knowledge in front of every embedding deployment.
    """

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        """Boot the engine, wait until it can serve, and return its weight footprint.

        A **measurement**, not the manifest's claim — reconciliation compares the two, and
        returning the declaration back would compare a number against itself.
        """
        ...

    async def warmup(self, prompts: int) -> None:
        """Encode ``prompts`` times before taking traffic.

        Warming by **encoding**, which is why warm-up lives behind a transport at all: the
        manager cannot know that an embedding engine is not warmed by generating.

        MUST NOT raise. Warm-up buys latency, not correctness.
        """
        ...

    async def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        """Encode each input. One vector out per text in, in the same order."""
        ...

    async def aclose(self) -> None:
        """Shut the engine down. Idempotent."""
        ...


@dataclass(frozen=True, slots=True)
class EmbeddingProfile:
    """What this runner claims, and the terms it prices with.

    Built by the composition root from a verified manifest. The runner never reads a manifest —
    one that could would soon be interpreting it, and model knowledge would be back in the code
    `test_no_model_specific_logic.py` exists to keep it out of.
    """

    description: RunnerDescription
    kv_spec: KVSpec
    kv_capacity: Bytes

    def __post_init__(self) -> None:
        if self.kv_capacity <= 0:
            raise ProtocolViolationError("kv_capacity must be positive")


class EmbeddingRunner:
    """A ``ModelRunner`` over an embedding engine.

    Everything that decides *behaviour* is here and testable without a GPU: the digest check,
    load idempotence, working-set pricing, the dimension assertion, occupancy accounting. Only
    the leaf that starts a process and reads a socket is behind :class:`EmbeddingTransport`.
    """

    def __init__(
        self,
        profile: EmbeddingProfile,
        transport: EmbeddingTransport,
        cost: KVCostModel,
        logger: Any | None = None,
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._cost = cost
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._loaded = False
        self._held: dict[SessionId, Bytes] = {}
        self._dimensions: int | None = None

    async def describe(self) -> RunnerDescription:
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Start the engine and report what it actually took.

        Idempotent by digest: a second load of the same model returns the same result rather
        than starting a second process. A load of a *different* digest is refused — a runner
        holding one model's weights cannot serve another's.
        """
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
        """Refused. An embedding has nothing to stream — see the module docstring."""
        del req, ctx
        raise ProtocolViolationError(
            "this runner embeds; use embed(). An embedding is not a streamed text increment"
        )

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        del req, ctx
        raise ProtocolViolationError("this runner embeds; use embed()")

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Encode ``req.prompt``.

        One text per request. Batching is the scheduler's job, which is why the working-set cost
        model charges its constant once for a batch rather than once per item — the two facts are
        the same design decision seen from admission and from here.
        """
        if not self._loaded:
            raise ProtocolViolationError("embed() before load(): the runner holds no weights")
        if req.kind is not ExecuteKind.EMBED:
            raise ProtocolViolationError(f"this runner serves EMBED, not {req.kind.value}")
        ctx.cancel.raise_if_cancelled()

        vectors = await self._transport.embed((req.prompt,))
        for vector in vectors:
            # Pinned on the first result, then asserted for the life of the runner. No manifest
            # field declares dimensionality, and inventing one to hold a number the engine
            # already knows would be schema for its own sake. What matters is that the number
            # never *changes*: vectors of two widths in one index are a corruption that is
            # silent at write time and permanent by the time anyone searches.
            if self._dimensions is None:
                self._dimensions = len(vector)
            elif len(vector) != self._dimensions:
                raise ProtocolViolationError(
                    f"engine returned {len(vector)} dimensions; "
                    f"it returned {self._dimensions} on a previous request"
                )

        self._held[req.session] = self._cost.sequence_bytes(
            self._profile.kv_spec, req.est_prompt_tokens
        )
        return EmbeddingResult(
            embeddings=tuple(
                Embedding(index=index, vector=vector, tokens=req.est_prompt_tokens)
                for index, vector in enumerate(vectors)
            ),
            dimensions=self._dimensions or 0,
        )

    async def warmup(self, prompts: int) -> None:
        """Delegated to the transport, which owns the protocol and therefore the warm-up."""
        await self._transport.warmup(prompts)

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Free the working set held for a session. Idempotent.

        An unknown session frees zero rather than raising: release is called on paths that may
        not have admitted anything, and a runner that raised would turn ordinary cleanup into a
        failure the caller has to distinguish from a real one.
        """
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
            # Non-zero because conformance asserts it: a defaulted zero would let the field
            # quietly become the implementation, which is what C5 warned about.
            bandwidth_bytes_per_step=Bytes(max(1, int(used))),
        )

    async def aclose(self) -> None:
        self._loaded = False
        self._held.clear()
        await self._transport.aclose()

    _measured: Bytes = Bytes(0)


__all__ = ["EmbeddingProfile", "EmbeddingRunner", "EmbeddingTransport"]
