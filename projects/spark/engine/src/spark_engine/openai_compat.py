"""``OpenAICompatRunner``: the first runner that drives a real inference engine.

A **peer** of ``EngineRunner``, not a modification of it. ``EngineRunner`` is the simulator and
stays exactly as it is; this is a second ``ModelRunner`` implementation, and the ABI is the seam
between them. That is the design's own position — *"The suite is the contract; anything that has
not run it is not a runner"* — so the thing that makes this real is not that it talks to a
socket, it is that it passes the same 19 conformance checks.

**Named for the API, not for the engine.** M0 selected llama.cpp, but what this drives is an
OpenAI-compatible completion endpoint, which vLLM also serves. Naming it after the protocol keeps
the file honest about its coupling and keeps a second engine from needing a second runner.

## What is here and what is behind the Protocol

Everything that decides *behaviour* is here and testable without a GPU: the digest check, load
idempotence, KV pricing, the interrupt checks, the terminal-chunk contract, occupancy accounting.
The only thing behind :class:`EngineTransport` is the leaf that actually starts a process and
reads bytes off a socket — which is the discipline the Phase 2 brief asks for, because a runner
whose decision rules are tangled with its I/O can only be verified on hardware.

## The one honest gap, stated plainly

``release()`` frees **our accounting**. The engine's own KV for a sequence is freed when its HTTP
request ends, which is why ``_execute`` closes the transport stream in a ``finally`` — the two
coincide, but they are not the same act. An OpenAI-compatible surface has no per-session eviction
call, so there is nothing stronger available without leaving the protocol.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Final, Protocol

from spark.common.clock import Clock
from spark.common.context import RequestContext
from spark.common.errors import ConfigurationError, ProtocolViolationError
from spark.common.ids import LeaseId, SessionId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos, Tokens, to_millis
from spark.interfaces.memory import KVCostModel, KVSpec
from spark.interfaces.runner import (
    Chunk,
    EmbeddingResult,
    ExecuteRequest,
    FinishReason,
    LoadError,
    LoadFailure,
    LoadProfile,
    LoadResult,
    ModelRunner,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
)
from spark.observability.logging import get_logger

COMPONENT: Final = "spark_engine.openai_compat"


@dataclass(frozen=True, slots=True)
class Completion:
    """One piece of generated text, as the engine reported it.

    ``tokens`` is the engine's count rather than ours: token accounting belongs to whatever did
    the tokenising, and a runner that re-counted would produce a second number that disagrees
    with the one the model actually spent.
    """

    text: str
    tokens: Tokens
    stop: bool
    """The engine reached its OWN stop condition — an end-of-sequence token or a stop string.

    Distinct from our ceiling being hit, and the distinction is the whole of ``FinishReason``:
    ``STOP`` means the model finished, ``LENGTH`` means we cut it off. A transport that always
    reported ``False`` would make every complete answer look truncated, and the desktop's
    continuation flow reads exactly that field.
    """


class CompletionStream(Protocol):
    """An iterator of completions that can be **closed**, which is the load-bearing half.

    ``AsyncIterator`` alone would not do: it makes no promise about ``aclose``, and closing is
    precisely how an abandoned generation stops costing a decode slot. Typing this as
    ``AsyncIterator`` and reaching for ``aclose`` anyway would be a lie the type checker
    correctly refused — so the requirement is written down instead. An ``async def`` generator
    satisfies all three methods for free, which is what every real transport will use.

    ``__aiter__`` returns ``AsyncIterator[Completion]``, not ``CompletionStream``. The
    self-referential form looked stronger and was in fact unsatisfiable: an ``async def``
    generator's ``__aiter__`` returns the generator typed as ``AsyncIterator``, so every real
    transport failed to conform and ``SubprocessTransport.complete`` reported an incompatible
    return type — while carrying a comment asserting that async generators satisfy this protocol
    structurally. One of the two was wrong, and it was the annotation.

    Nothing is lost by relaxing it. ``aclose`` is declared on the protocol itself, and every
    caller closes the object it was handed rather than the result of ``__aiter__`` — which is
    what ``async for`` consumes and immediately discards.
    """

    def __aiter__(self) -> AsyncIterator[Completion]: ...

    async def __anext__(self) -> Completion: ...

    async def aclose(self) -> None: ...


class EngineTransport(Protocol):
    """The only surface that touches a process or a socket.

    Deliberately narrow. Everything else a runner does is arithmetic and policy, and lives in
    :class:`OpenAICompatRunner` where it can be tested on any machine.

    ``warmup`` is here rather than in the manager because **warming is protocol-specific**: a
    generating engine warms by generating, an embedding engine by encoding. The manager used to
    issue ``ExecuteKind.GENERATE`` for every model, which is knowledge a generic component
    should not hold and which would have sent a generate request to an embedding engine the
    first time one existed.
    """

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        """Boot the engine, wait until it can serve, and return its weight footprint.

        The return value is a **measurement**, and the conformance suite checks it against the
        manifest's declaration within tolerance. Returning the declared figure back would make
        reconciliation compare a number against itself.

        Raises to refuse the load; the runner maps that to a ``LoadError``.
        """
        ...

    async def warmup(self, prompts: int) -> None:
        """Exercise the engine ``prompts`` times before it takes traffic.

        MUST NOT raise: warm-up is an optimisation, and a model that loaded and reconciled is
        serviceable whether or not it warmed.
        """
        ...

    def complete(self, prompt: str, max_tokens: Tokens) -> CompletionStream:
        """Stream a completion. Closing the iterator must stop the generation.

        Not ``async def``, so the iterator is returned directly and the runner can close it in a
        ``finally`` — which is what actually frees the engine's KV for an abandoned request.
        """
        ...

    async def aclose(self) -> None:
        """Shut the engine down. Idempotent."""
        ...


@dataclass(frozen=True, slots=True)
class RunnerProfile:
    """What this runner claims, and the terms it prices KV with.

    Built by the composition root from a verified manifest. The runner never reads a manifest —
    one that could would soon be interpreting it, and model knowledge would be back in the code
    that `test_no_model_specific_logic.py` exists to keep it out of.
    """

    description: RunnerDescription
    kv_spec: KVSpec
    kv_capacity: Bytes

    def __post_init__(self) -> None:
        if self.kv_capacity <= 0:
            # Zero capacity makes `RunnerStats.kv_saturated` permanently true, so a healthy
            # runner reports itself unable to serve and readiness never arrives.
            raise ConfigurationError("kv_capacity must be positive")


@dataclass(slots=True)
class _Loaded:
    """State that exists only after a successful load. Absent means not loaded."""

    result: LoadResult
    capacity: Bytes
    lease: LeaseId
    fence: int
    sequences: dict[SessionId, Bytes] = field(default_factory=dict)


class OpenAICompatRunner:
    """A ``ModelRunner`` that drives an OpenAI-compatible engine over a transport."""

    __slots__ = ("_clock", "_cost", "_loaded", "_log", "_profile", "_transport")

    def __init__(
        self,
        profile: RunnerProfile,
        transport: EngineTransport,
        clock: Clock,
        cost: KVCostModel,
        logger: Any | None = None,
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._clock = clock
        self._cost = cost
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._loaded: _Loaded | None = None

    # --- the five methods --------------------------------------------------

    async def describe(self) -> RunnerDescription:
        """Answerable before load: the manager checks it before granting bytes."""
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Start the engine, or refuse. Idempotent, and refuses a foreign digest.

        The digest is checked **before** the transport is touched. Booting a process for an
        artefact this runner was not built for would spend seconds and gigabytes discovering
        something a string comparison already knew.
        """
        if self._loaded is not None:
            # Not a re-measurement: the manager reserved these bytes once, and a second load
            # reporting them again makes the ledger wrong in the direction that kills the box.
            return Ok(self._loaded.result)

        if profile.digest != self._profile.description.digest:
            return Err(
                LoadError(failure=LoadFailure.MANIFEST_MISMATCH, code="digest_not_this_runner")
            )

        started_ns = self._clock.now_ns()
        try:
            measured = await self._transport.start(profile.engine_args)
        except Exception as exc:
            # Broad on purpose. A transport can fail by raising almost anything — a spawn
            # error, a timeout, a refused connection, a malformed readiness reply — and the
            # contract this method owes its caller is "a LoadResult or a LoadError". An
            # exception escaping here would take down the engine process on a bad manifest.
            #
            # **Logged before it is narrowed.** `LoadError.code` is deliberately a stable
            # identifier and never a formatted message, which is right for the ABI and useless
            # for an operator: `code='TransportError'` says a load failed and not one word
            # about why. The detail exists exactly once, here, so this is the only place it can
            # be preserved — and it was lost on the first real run, where the reason turned out
            # to be an executable that was not on PATH.
            self._log.error(
                "engine_load_failed",
                component=COMPONENT,
                code=type(exc).__name__,
                # The message, not the prompt: nothing user-supplied reaches a transport error.
                detail=str(exc),
                argv_head=profile.engine_args[0] if profile.engine_args else "",
            )
            return Err(LoadError(failure=LoadFailure.INTERNAL, code=type(exc).__name__))

        if measured <= 0:
            return Err(LoadError(failure=LoadFailure.INTERNAL, code="nothing_measured"))

        result = LoadResult(
            description=self._profile.description,
            actual_bytes=measured,
            load_ms=to_millis(Nanos(self._clock.now_ns() - started_ns)),
        )
        self._loaded = _Loaded(
            result=result,
            capacity=(
                profile.kv_pool_bytes if profile.kv_pool_bytes > 0 else self._profile.kv_capacity
            ),
            lease=profile.lease,
            fence=profile.fence,
        )
        return Ok(result)

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Not ``async def``: the iterator is returned directly, as the ABI requires."""
        return self._execute(req, ctx)

    async def _execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream the engine's output, charging KV, and stop the moment it should.

        The stream **always** ends with a chunk carrying a ``finish`` reason — including on
        cancellation, deadline and error. That terminal chunk is the ABI's only completion
        signal, so a client that had to distinguish "the iterator ended" from "the runner died"
        could not.

        Cancellation and the deadline are checked **before the first piece is requested and
        before every piece after it.** Checking only after a piece arrives would mean a request
        cancelled while the engine was thinking still waits for a token nobody will read.
        """
        loaded = self._loaded
        if loaded is None:
            # A caller bug, not a runtime condition: nothing dispatches to a runner that is not
            # READY. Raised rather than reported as an ERROR chunk, because a finish reason
            # would let the mistake look like a normal empty answer.
            raise ProtocolViolationError("execute() before load(): the runner holds no weights")

        if self._charge(loaded, req) is None:
            yield _final(0, FinishReason.ERROR)
            return

        ceiling = int(req.max_output_tokens)
        emitted = 0
        index = 0
        stream = self._transport.complete(req.prompt, req.max_output_tokens)
        iterator = aiter(stream)
        try:
            while True:
                stop = self._interrupted(ctx)
                if stop is not None:
                    yield _final(index, stop)
                    return
                if emitted >= ceiling:
                    # The ceiling was reached exactly. Reported as truncation because the model
                    # had more to say and was not allowed to say it.
                    yield _final(index, FinishReason.LENGTH)
                    return
                try:
                    piece = await anext(iterator)
                except StopAsyncIteration:
                    break

                # Clamped, never trusted. KV was reserved for the admitted length, so a
                # transport that over-produced would have used memory nobody granted — the
                # same defect as under-declaring weights, arriving one sequence at a time.
                tokens = min(int(piece.tokens), ceiling - emitted)
                emitted += tokens
                hit_ceiling = emitted >= ceiling
                done = piece.stop or hit_ceiling
                yield Chunk(
                    sequence=index,
                    text=piece.text,
                    tokens=Tokens(tokens),
                    # STOP means the model finished; LENGTH means we cut it off. A client
                    # deciding whether to offer "continue" reads exactly this.
                    finish=(FinishReason.STOP if piece.stop else FinishReason.LENGTH)
                    if done
                    else None,
                )
                index += 1
                if done:
                    return
        finally:
            # What actually frees the engine's KV for this sequence. Reached on every exit —
            # completion, cancellation, deadline, or the consumer walking away — because an
            # abandoned generation that keeps decoding is a decode slot spent on nobody.
            await stream.aclose()

        # The engine ended without signalling its own stop. Treated as a normal completion:
        # there is nothing left to generate, and reporting LENGTH would tell a client it was
        # truncated when it was not.
        yield _final(index, FinishReason.STOP)

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Refused: this runner drives a completion endpoint, which does not embed.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        vectors and no error cannot tell "this model does not embed" from "this text embedded
        to nothing".
        """
        del req, ctx
        raise ProtocolViolationError("this runner serves completions, not embeddings")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        """Refused: this runner drives a completion endpoint, which does not score.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        scores and no error cannot tell "this model does not rerank" from "nothing was relevant".
        """
        del req, ctx
        raise ProtocolViolationError("this runner serves completions, not reranking")

    async def warmup(self, prompts: int) -> None:
        """Delegated to the transport, which owns the protocol and therefore the warm-up."""
        await self._transport.warmup(prompts)

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Idempotent, and safe for a session never seen.

        Both are normal rather than exceptional: cancellation and the TTL sweeper race by
        design, so release runs twice for the same sequence routinely, and a cleanup path that
        raised on the second call would turn a race into an incident.

        Frees **our accounting**. See the module docstring: the engine's own KV goes when the
        request closes, which ``_execute``'s ``finally`` guarantees.
        """
        loaded = self._loaded
        freed = loaded.sequences.pop(session, Bytes(0)) if loaded is not None else Bytes(0)
        return ReleaseReceipt(
            session=session,
            freed_bytes=freed,
            zeroized=True,
            released_at_ns=self._clock.now_ns(),
        )

    async def stats(self) -> RunnerStats:
        """Cheap: the scheduler polls this every tick.

        Answerable before load, with zero capacity — which reads as saturated, and is the
        correct thing for a runner holding no weights to say about its ability to accept work.
        """
        loaded = self._loaded
        if loaded is None:
            return RunnerStats(
                kv_bytes_used=Bytes(0),
                kv_bytes_capacity=Bytes(0),
                active_sequences=0,
                batch_width=0,
                step_latency_ms=Millis(0),
                bandwidth_bytes_per_step=Bytes(0),
            )
        used = Bytes(sum(int(value) for value in loaded.sequences.values()))
        active = len(loaded.sequences)
        return RunnerStats(
            kv_bytes_used=used,
            kv_bytes_capacity=loaded.capacity,
            active_sequences=active,
            batch_width=active,
            step_latency_ms=Millis(0),
            # KV re-read per decode step plus the resident weights. The scheduler's latency
            # lever reads this, and a zero makes the bandwidth ledger unbuildable.
            bandwidth_bytes_per_step=Bytes(int(used) + int(loaded.result.actual_bytes)),
        )

    async def aclose(self) -> None:
        """Shut the engine down. Not part of the ABI; the composition root owns teardown."""
        await self._transport.aclose()

    # --- internals ---------------------------------------------------------

    def _charge(self, loaded: _Loaded, req: ExecuteRequest) -> Bytes | None:
        """Price the sequence and record it, or refuse because the pool is full.

        Priced through the injected cost model rather than a formula written here, so the
        arithmetic admission reserves against and the arithmetic this runner occupies memory
        with are the same arithmetic. Two copies would drift, and the drift would look like an
        allocator bug.
        """
        already = loaded.sequences.get(req.session)
        if already is not None:
            return already

        tokens = Tokens(int(req.est_prompt_tokens) + int(req.max_output_tokens))
        cost = self._cost.sequence_bytes(self._profile.kv_spec, tokens)
        used = sum(int(value) for value in loaded.sequences.values())
        if used + int(cost) > int(loaded.capacity):
            return None
        loaded.sequences[req.session] = cost
        return cost

    def _interrupted(self, ctx: RequestContext) -> FinishReason | None:
        """Cancellation first, then the deadline.

        Order matters for the record: a client that disconnected and a request that ran out of
        budget are different events, and by the time a deadline is noticed it is almost always
        also observable as a cancel. Reporting both as ``CANCELLED`` would hide a latency
        regression as client churn.
        """
        if ctx.cancel.cancelled:
            return FinishReason.CANCELLED
        if ctx.deadline.expired(self._clock):
            return FinishReason.DEADLINE
        return None


def _final(sequence: int, reason: FinishReason) -> Chunk:
    """A terminal chunk carries no tokens.

    Non-zero tokens on a cancelled stream fails ``a_pre_cancelled_request_does_no_work``: that
    check asserts a request nobody is waiting for produced no output, and a token counted here
    is output.
    """
    return Chunk(sequence=sequence, text="", tokens=Tokens(0), finish=reason)


_: type[ModelRunner] = OpenAICompatRunner  # structural conformance check
