"""``OcrRunner``: the third non-LLM kind — text via ``execute``, no ABI bump.

S3-M12's architectural proof. OCR returns text, so it reuses ``ModelRunner.execute`` →
``Chunk`` rather than adding an ``ocr()`` method. That is the point: embed/rerank needed ABI
evolution because ``Chunk`` cannot carry vectors or scores; a text-returning kind does not.

Nothing above this file learns that OCR exists except through the manifest's ``runner: ocr``,
the dispatch table entry, and the gateway producer route.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Final, Protocol

from spark.common.clock import Clock, SystemClock
from spark.common.context import RequestContext
from spark.common.errors import ProtocolViolationError
from spark.common.ids import SessionId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.memory import KVCostModel, KVSpec
from spark.interfaces.runner import (
    Chunk,
    EmbeddingResult,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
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

COMPONENT: Final = "spark_engine.ocr"


class OcrTransport(Protocol):
    async def start(self, argv: tuple[str, ...]) -> Bytes: ...

    async def warmup(self, prompts: int) -> None: ...

    async def ocr(self, document: str, *, max_tokens: int = 64) -> str: ...

    async def aclose(self) -> None: ...


@dataclass(frozen=True, slots=True)
class OcrProfile:
    description: RunnerDescription
    kv_spec: KVSpec
    kv_capacity: Bytes

    def __post_init__(self) -> None:
        if self.kv_capacity <= 0:
            raise ProtocolViolationError("kv_capacity must be positive")


class OcrRunner:
    """A ``ModelRunner`` that extracts text and yields it as ``Chunk``s."""

    def __init__(
        self,
        profile: OcrProfile,
        transport: OcrTransport,
        cost: KVCostModel,
        clock: Clock | None = None,
        logger: Any | None = None,
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._cost = cost
        # Needed to read the request deadline. Defaulted rather than required for the same
        # reason ``logger`` is: every existing construction keeps working, and a runner that
        # could not tell the time would have to ignore the deadline, which is what it did.
        self._clock = clock if clock is not None else SystemClock()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._loaded = False
        self._held: dict[SessionId, Bytes] = {}
        self._measured: Bytes = Bytes(0)

    async def describe(self) -> RunnerDescription:
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        if profile.digest != self._profile.description.digest:
            return Err(LoadError(failure=LoadFailure.MANIFEST_MISMATCH, code="digest_mismatch"))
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
        return self._execute(req, ctx)

    async def _execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        if not self._loaded:
            raise ProtocolViolationError("execute() before load(): the runner holds no weights")
        if req.kind is not ExecuteKind.OCR:
            raise ProtocolViolationError(f"this runner serves OCR, not {req.kind.value}")

        # Reported as a terminal ``Chunk``, not raised. This kind reuses ``Chunk``, whose
        # ``finish`` field is documented as *the ABI's only completion signal* — and the whole
        # S3-M12 claim is that a text-returning kind needs no ABI bump because ``Chunk`` already
        # describes it. A runner that raises here would be reusing the type while declining the
        # contract that comes with it: the caller could not tell a cancelled extraction from a
        # dead engine, which is precisely what the terminal reason exists to distinguish.
        #
        # Checked only before the forward pass. Unlike generation there are no decode steps to
        # check between, so this is the one point at which an interrupt can be observed — the
        # same argument the embedding profile makes. Re-checking afterwards would discard
        # completed work without saving any of the cost that was already paid.
        stop = self._interrupted(ctx)
        if stop is not None:
            yield Chunk(sequence=0, text="", tokens=Tokens(0), finish=stop)
            return

        ceiling = max(1, int(req.max_output_tokens) if int(req.max_output_tokens) > 0 else 64)
        text = await self._transport.ocr(req.prompt, max_tokens=ceiling)
        self._held[req.session] = self._cost.sequence_bytes(
            self._profile.kv_spec, req.est_prompt_tokens
        )
        yield Chunk(
            sequence=0,
            text=text,
            tokens=Tokens(max(1, len(text) // 4)),
            finish=FinishReason.STOP,
        )

    def _interrupted(self, ctx: RequestContext) -> FinishReason | None:
        """Cancellation first, then the deadline.

        Order matters for the record, and the reason is the one ``NullRunner`` gives: a client
        that disconnected and a request that ran out of budget are different events, and by the
        time a deadline is noticed it is almost always also observable as a cancel. Reporting
        both as ``CANCELLED`` would hide a latency regression as client churn.
        """
        if ctx.cancel.cancelled:
            return FinishReason.CANCELLED
        if ctx.deadline.expired(self._clock):
            return FinishReason.DEADLINE
        return None

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        del req, ctx
        raise ProtocolViolationError("this runner extracts text; use execute()")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        del req, ctx
        raise ProtocolViolationError("this runner extracts text; use execute()")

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


__all__ = ["OcrProfile", "OcrRunner", "OcrTransport"]
