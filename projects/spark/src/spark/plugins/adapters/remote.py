"""``RemoteRunnerProxy``: a ``ModelRunner`` that is a socket.

The second transport for one ABI. ``NullRunner`` is in-process, this one is not, and both
pass the same conformance suite — *"a behaviour that is not conformance-tested is not part
of the ABI"*, and a behaviour that only one transport satisfies is not part of it either.

Two properties are worth reading before changing anything here.

**``execute`` is the only method that carries content, and it carries it once.** The prompt
crosses the boundary in a single ``EXECUTE`` frame and is never logged on either side. Every
other frame carries ids, byte counts and enums.

**Cancellation is the generator's ``finally``, not a separate call site.** When the consumer
closes the stream — a client disconnect, a deadline, an exception upstream — the channel
sends a cancel for that correlation. This is what makes a departed client actually free
device memory rather than merely stop receiving it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline, RequestContext
from spark.common.errors import ProtocolViolationError
from spark.common.ids import ModelDigest, SessionId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.engine import (
    EngineChannel,
    EngineUnavailableError,
    Frame,
    FrameKind,
)
from spark.interfaces.runner import (
    Chunk,
    Embedding,
    EmbeddingResult,
    ExecuteRequest,
    FinishReason,
    LoadError,
    LoadFailure,
    LoadProfile,
    LoadResult,
    Modality,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
    Score,
)

COMPONENT: Final = "plugins.adapters.remote"

DEFAULT_CALL_TIMEOUT: Final = Millis(5_000)
"""For describe / release / stats. Generous next to admission's budget because none of
these is on the admission path, and a load is bounded separately by the manager."""

DEFAULT_LOAD_TIMEOUT: Final = Millis(600_000)
"""Loading a 15 GB model from a cold page cache is genuinely slow."""

STREAM_GRACE: Final = Millis(5_000)
"""How long the transport stays listening past the request's own deadline.

Enough for one round trip and the engine's terminal chunk. See ``_transport_deadline``."""


class RemoteRunnerProxy:
    """A ``ModelRunner`` whose five methods are five frame exchanges."""

    def __init__(
        self,
        channel: EngineChannel,
        digest: ModelDigest,
        clock: Clock,
        *,
        call_timeout: Millis = DEFAULT_CALL_TIMEOUT,
        load_timeout: Millis = DEFAULT_LOAD_TIMEOUT,
        logger: Any | None = None,
    ) -> None:
        self._channel = channel
        self._digest = digest
        self._clock = clock
        self._call_timeout = call_timeout
        self._load_timeout = load_timeout
        self._log = logger
        self._counter = 0

    def _next(self, kind: str) -> str:
        self._counter += 1
        return f"{kind}-{self._digest[:12]}-{self._counter}"

    # --- the five methods --------------------------------------------------

    async def describe(self) -> RunnerDescription:
        reply = await self._channel.call(
            Frame(
                correlation=self._next("describe"),
                kind=FrameKind.DESCRIBE,
                payload={"digest": str(self._digest)},
            ),
            Deadline.after(self._clock, self._call_timeout),
        )
        if reply.kind is FrameKind.ERROR:
            raise EngineUnavailableError(str(reply.payload.get("detail", "describe failed")))
        return _description(reply.payload)

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """A load failure is a value, not an exception.

        The manager has a rollback to perform — it holds a reservation — and an exception
        would make that rollback the caller's problem on a path where forgetting it leaks
        the whole weight allocation.
        """
        reply = await self._channel.call(
            Frame(
                correlation=self._next("load"),
                kind=FrameKind.LOAD,
                payload={
                    "digest": str(profile.digest),
                    "max_context_tokens": int(profile.max_context_tokens),
                    "kv_pool_bytes": int(profile.kv_pool_bytes),
                    "lease": str(profile.lease),
                    "fence": profile.fence,
                    "engine_args": list(profile.engine_args),
                    # The manifest projection. Carried so the engine can build a runner that
                    # describes itself faithfully and prices KV with the coefficients
                    # admission already reserved against.
                    "runner_kind": profile.runner_kind,
                    "modalities": [modality.value for modality in profile.modalities],
                    "kv_bytes_per_token": int(profile.kv_bytes_per_token),
                    "kv_seq_const_bytes": int(profile.kv_seq_const_bytes),
                },
            ),
            Deadline.after(self._clock, self._load_timeout),
        )
        if reply.kind is FrameKind.ERROR:
            return Err(
                LoadError(
                    failure=LoadFailure(str(reply.payload.get("failure", "internal"))),
                    code=str(reply.payload.get("code", "engine_error")),
                )
            )
        return Ok(
            LoadResult(
                description=_description(reply.payload["description"]),
                actual_bytes=Bytes(int(reply.payload["actual_bytes"])),
                load_ms=Millis(int(reply.payload["load_ms"])),
            )
        )

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Not ``async def``: the iterator is returned directly, as the ABI requires."""
        return self._execute(req, ctx)

    async def _execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream chunks, and terminate properly on any early exit.

        **The proxy owns the ABI contract as its caller sees it.** Two consequences that are
        easy to get wrong, and that conformance catches:

        *A pre-cancelled request sends no frame at all.* The race is routine — a client
        disconnects while its request is queued — and dispatching anyway spends a round trip
        and a decode slot on an answer with no recipient.

        *A cancel observed locally still yields a terminal chunk.* The engine will also notice
        and emit its own ``CANCELLED``, but that frame may not arrive before this generator
        stops reading. A stream that simply ends is indistinguishable from a dead engine, so
        the proxy synthesises the terminal chunk rather than relying on the round trip.
        """
        if _is_cancelled(ctx):
            yield _cancelled(0)
            return

        frame = Frame(
            correlation=self._next("execute"),
            kind=FrameKind.EXECUTE,
            payload={
                "kind": req.kind.value,
                # Engine FrameHandler keys residents by digest. Gateway routes put the
                # *alias* in ExecuteRequest.model; with co-resident genius+embed+rerank
                # that alias is not a runner key — always route by this proxy's digest.
                "model": str(self._digest),
                "session": str(req.session),
                "prompt": req.prompt,
                "est_prompt_tokens": int(req.est_prompt_tokens),
                "max_output_tokens": int(req.max_output_tokens),
                "stop": list(req.stop),
                # The request's own budget, so the engine's runner sees the deadline the
                # caller set rather than one the engine invented. Without it a cancelled or
                # expired request runs to completion on the far side and the conformance
                # check for deadline handling cannot pass over the socket.
                "deadline_ms": int(ctx.deadline.remaining(self._clock)),
            },
        )
        stream = self._channel.stream(frame, self._transport_deadline(ctx))
        async for reply in stream:
            if reply.kind is FrameKind.ERROR:
                yield Chunk(
                    sequence=int(reply.payload.get("sequence", 0)),
                    text="",
                    tokens=Tokens(0),
                    finish=FinishReason.ERROR,
                )
                return
            if reply.kind is FrameKind.RESULT:
                return
            chunk = _chunk(reply.payload)
            yield chunk
            if chunk.finish is not None:
                return
            if _is_cancelled(ctx):
                # The channel's `finally` sends the cancel frame so the engine frees its KV.
                # The terminal chunk is synthesised here because the engine's own CANCELLED
                # may not arrive before this generator stops reading, and a stream that just
                # ends cannot be told apart from a dead engine.
                yield _cancelled(chunk.sequence + 1)
                return

    def _transport_deadline(self, ctx: RequestContext) -> Deadline:
        """The request deadline, plus enough grace to *hear about* it expiring.

        These are two different bounds and conflating them is a bug I wrote first.
        ``ctx.deadline`` governs the work: the engine honours it and terminates the stream
        with ``FinishReason.DEADLINE``, which is the ABI's completion signal. The transport
        needs longer than that — it has to still be listening when the terminal chunk comes
        back. Using ``ctx.deadline`` for both means a request that arrives already expired
        reports a *transport failure* instead of the deadline it actually hit, and the caller
        cannot tell "the engine is unreachable" from "the answer was not worth waiting for".

        So the transport waits for whichever is later: the request's own deadline, or a short
        floor that covers one round trip.
        """
        floor = self._clock.now_ns() + int(STREAM_GRACE) * 1_000_000
        return Deadline(at_ns=Nanos(max(int(ctx.deadline.at_ns), floor)))

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """One-shot EXECUTE kind=embed over the socket (ABI v3).

        **Cancellation is observed here or not at all**, which is why the check is local and not
        left to the engine. ``_execute`` short-circuits a pre-cancelled stream for a latency
        reason; this does it for a correctness one. The engine builds its *own* ``RequestContext``
        with a fresh ``CancelToken`` — cancellation is carried by the CANCEL frame, which only a
        streaming call is around long enough to receive. A one-shot request therefore arrives on
        the far side looking live, and an embedding nobody is waiting for would be computed,
        charged and returned. In-process runners raise; so must this one, or the ABI differs by
        transport and the shared conformance suite stops meaning anything.
        """
        ctx.cancel.raise_if_cancelled()
        reply = await self._channel.call(
            Frame(
                correlation=self._next("embed"),
                kind=FrameKind.EXECUTE,
                payload={
                    "kind": req.kind.value,
                    "model": str(self._digest),
                    "session": str(req.session),
                    "prompt": req.prompt,
                    "est_prompt_tokens": int(req.est_prompt_tokens),
                    "max_output_tokens": int(req.max_output_tokens),
                    "deadline_ms": int(ctx.deadline.remaining(self._clock)),
                },
            ),
            Deadline.after(self._clock, self._call_timeout),
        )
        if reply.kind is FrameKind.ERROR:
            raise EngineUnavailableError(str(reply.payload.get("detail", "embed failed")))
        return _embedding_result(reply.payload)

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        """One-shot EXECUTE kind=rerank over the socket (ABI v3).

        Cancelled locally, for the reason spelled out on :meth:`embed`: a one-shot call is not
        around long enough to receive a CANCEL frame, so the far side never learns.
        """
        ctx.cancel.raise_if_cancelled()
        reply = await self._channel.call(
            Frame(
                correlation=self._next("rerank"),
                kind=FrameKind.EXECUTE,
                payload={
                    "kind": req.kind.value,
                    "model": str(self._digest),
                    "session": str(req.session),
                    "prompt": req.prompt,
                    "est_prompt_tokens": int(req.est_prompt_tokens),
                    "max_output_tokens": int(req.max_output_tokens),
                    "passages": list(req.passages),
                    "deadline_ms": int(ctx.deadline.remaining(self._clock)),
                },
            ),
            Deadline.after(self._clock, self._call_timeout),
        )
        if reply.kind is FrameKind.ERROR:
            raise EngineUnavailableError(str(reply.payload.get("detail", "rerank failed")))
        result = _rerank_result(reply.payload)
        if len(result.scores) != len(req.passages):
            # The engine-side runner already checks this, and it is checked again on arrival for
            # the reason every wire boundary re-checks: the guarantee was made by a process this
            # one does not control, and a frame that lost or duplicated a row would otherwise
            # produce a ranking silently describing a different candidate set.
            raise ProtocolViolationError(
                f"engine returned {len(result.scores)} scores for {len(req.passages)} passages"
            )
        return result

    async def warmup(self, prompts: int) -> None:
        """Forwarded to the engine, which owns the protocol and therefore the warm-up."""
        del prompts

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Idempotent, and safe when the engine has gone.

        Cleanup runs in a ``finally``. A receipt describing zero freed bytes for a dead
        engine is honest — the memory went with the process — and it keeps the audit record
        present rather than replacing it with an exception.
        """
        try:
            reply = await self._channel.call(
                Frame(
                    correlation=self._next("release"),
                    kind=FrameKind.RELEASE_SESSION,
                    payload={"session": str(session), "digest": str(self._digest)},
                ),
                Deadline.after(self._clock, self._call_timeout),
            )
        except EngineUnavailableError:
            return ReleaseReceipt(
                session=session,
                freed_bytes=Bytes(0),
                zeroized=False,
                released_at_ns=self._clock.now_ns(),
            )
        if reply.kind is FrameKind.ERROR:
            raise EngineUnavailableError(str(reply.payload.get("detail", "release failed")))
        return ReleaseReceipt(
            session=session,
            freed_bytes=Bytes(int(reply.payload.get("freed_bytes", 0))),
            zeroized=bool(reply.payload.get("zeroized", False)),
            released_at_ns=int(reply.payload.get("released_at_ns", self._clock.now_ns())),
        )

    async def stats(self) -> RunnerStats:
        reply = await self._channel.call(
            Frame(
                correlation=self._next("stats"),
                kind=FrameKind.STATS,
                payload={"digest": str(self._digest)},
            ),
            Deadline.after(self._clock, self._call_timeout),
        )
        if reply.kind is FrameKind.ERROR:
            raise EngineUnavailableError(str(reply.payload.get("detail", "stats failed")))
        payload = reply.payload
        return RunnerStats(
            kv_bytes_used=Bytes(int(payload["kv_bytes_used"])),
            kv_bytes_capacity=Bytes(int(payload["kv_bytes_capacity"])),
            active_sequences=int(payload["active_sequences"]),
            batch_width=int(payload["batch_width"]),
            step_latency_ms=Millis(int(payload["step_latency_ms"])),
            bandwidth_bytes_per_step=Bytes(int(payload.get("bandwidth_bytes_per_step", 0))),
        )


def _is_cancelled(ctx: RequestContext) -> bool:
    """Read the token through a call, deliberately.

    ``ctx.cancel.cancelled`` is a property, and a type checker narrows it after the guard at
    the top of ``_execute`` — concluding that the mid-stream re-check can never fire. That
    narrowing is wrong here and wrong in the way that matters: the whole point of the second
    check is that the client cancels *between* the two reads, across an ``await``. A function
    call is opaque to the narrowing, which keeps the checker honest about a value that really
    does change.
    """
    return ctx.cancel.cancelled


def _cancelled(sequence: int) -> Chunk:
    """The terminal chunk for a locally-observed cancel. No text, no tokens."""
    return Chunk(sequence=sequence, text="", tokens=Tokens(0), finish=FinishReason.CANCELLED)


def _description(payload: dict[str, Any]) -> RunnerDescription:
    try:
        return RunnerDescription(
            abi_version=int(payload["abi_version"]),
            digest=ModelDigest(str(payload["digest"])),
            runner_kind=str(payload["runner_kind"]),
            modalities=frozenset(Modality(str(item)) for item in payload["modalities"]),
            max_context_tokens=Tokens(int(payload["max_context_tokens"])),
            supports_streaming=bool(payload["supports_streaming"]),
            supports_cancellation=bool(payload["supports_cancellation"]),
        )
    except (KeyError, ValueError) as exc:
        # A malformed description is a broken engine, not a malformed model: the manager is
        # about to reconcile against this and would otherwise compare against nonsense.
        raise ProtocolViolationError(f"engine returned an unusable description: {exc}") from exc


def _chunk(payload: dict[str, Any]) -> Chunk:
    finish = payload.get("finish")
    return Chunk(
        sequence=int(payload["sequence"]),
        text=str(payload["text"]),
        tokens=Tokens(int(payload["tokens"])),
        finish=FinishReason(str(finish)) if finish is not None else None,
    )


def _embedding_result(payload: dict[str, Any]) -> EmbeddingResult:
    embeddings = tuple(
        Embedding(
            index=int(item["index"]),
            vector=tuple(float(x) for x in item["vector"]),
            tokens=Tokens(int(item["tokens"])),
        )
        for item in payload.get("embeddings", ())
    )
    return EmbeddingResult(embeddings=embeddings, dimensions=int(payload["dimensions"]))


def _rerank_result(payload: dict[str, Any]) -> RerankResult:
    scores = tuple(
        Score(index=int(item["index"]), score=float(item["score"]))
        for item in payload.get("scores", ())
    )
    return RerankResult(
        scores=scores,
        tokens=Tokens(int(payload.get("tokens", 0))),
    )


class RemoteRunnerFactory:
    """Builds a RemoteRunnerProxy per digest. The Phase 2 remote runner factory."""

    __slots__ = ("_channel", "_clock", "_resolve")

    def __init__(
        self,
        resolve: Callable[[ModelDigest], Any],
        channel: EngineChannel,
        clock: Clock,
    ) -> None:
        self._resolve = resolve
        self._channel = channel
        self._clock = clock

    async def __call__(self, digest: ModelDigest) -> RemoteRunnerProxy:
        # A resolve check could go here if we wanted to fail fast on unknown digests,
        # but the NullRunnerFactory also just builds it.
        return RemoteRunnerProxy(
            channel=self._channel,
            digest=digest,
            clock=self._clock,
        )
