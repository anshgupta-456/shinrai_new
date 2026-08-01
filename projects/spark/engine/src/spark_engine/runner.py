"""``EngineRunner``: the engine-side runner, and the seam the real engine fills in M4.

Until M0 names an inference engine there is nothing to drive, so this simulates generation.
That sounds unimportant and is not: it is the runner the engine process actually serves, so
every frame path, cancellation, release receipt and statistic the control plane sees in
Phase 2 comes from here.

**It passes the full 19-check conformance suite.** An earlier version failed seven of them —
it reported the KV pool as its weight footprint, accepted any digest, ignored a pre-existing
cancellation, overran a one-token ceiling, ignored an expired deadline, and reported zero KV
capacity so ``kv_saturated`` was permanently true. All of that passed its own bespoke tests.
The suite is the contract; anything that has not run it is not a runner.

Three properties mirror ``NullRunner``, for the same reasons:

**It cannot compute its own capabilities.** Everything it reports comes from a profile the
composition root builds, which is what keeps model knowledge out of the runner.

**It is honest.** No switch makes it under-declare or ignore a cancel. Misbehaviour belongs
in test doubles, where lying is the purpose.

**It is slow only when asked**, on the injected clock, so a test advances a fake clock rather
than sleeping.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Final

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

FILLER: Final = ("spark", "engine", "runner", "ok")
"""Deterministic filler, cycled.

Unrelated to the prompt on purpose. Echoing the input back is the obvious choice and the
wrong one: it would put user content into every fixture, snapshot and failure dump this
runner appears in, creating a content path with no owner.
"""


@dataclass(frozen=True, slots=True)
class EngineProfile:
    """What this runner claims, and the terms it prices KV with.

    Assembled by the engine's composition root from a verified manifest. The runner never
    reads a manifest — one that could parse a manifest would soon be interpreting it.
    """

    description: RunnerDescription
    weight_bytes: Bytes
    """What ``load`` reports as actually used.

    The *weight* footprint, not the KV grant. The earlier version returned
    ``profile.kv_pool_bytes`` here, which made reconciliation compare a weights declaration
    against a KV figure — two numbers with no reason to agree.
    """

    kv_spec: KVSpec
    kv_capacity: Bytes
    """The KV pool this runner accounts against.

    Non-zero, always. Zero capacity makes ``RunnerStats.kv_saturated`` permanently true, so a
    healthy runner reports itself unable to serve and readiness never comes up.
    """

    def __post_init__(self) -> None:
        if self.weight_bytes <= 0:
            raise ConfigurationError("engine runner weight_bytes must be positive")
        if self.kv_capacity <= 0:
            raise ConfigurationError("engine runner kv_capacity must be positive")


@dataclass(frozen=True, slots=True)
class EnginePolicy:
    """Simulated timing. Zero everywhere by default, so tests are instant."""

    load_ms: Millis = Millis(0)
    step_ms: Millis = Millis(0)
    tokens_per_chunk: Tokens = Tokens(1)
    response_tokens: Tokens = Tokens(8)

    def __post_init__(self) -> None:
        if self.tokens_per_chunk <= 0:
            raise ConfigurationError("tokens_per_chunk must be positive")
        if self.response_tokens < 0:
            raise ConfigurationError("response_tokens must not be negative")


@dataclass(slots=True)
class _Loaded:
    """State that exists only after a successful load. Absent means not loaded."""

    result: LoadResult
    capacity: Bytes
    lease: LeaseId
    fence: int
    engine_args: tuple[str, ...]
    sequences: dict[SessionId, Bytes] = field(default_factory=dict)


class EngineRunner:
    """A ``ModelRunner`` served from the engine process."""

    __slots__ = ("_clock", "_cost", "_loaded", "_policy", "_profile")

    def __init__(
        self,
        profile: EngineProfile,
        clock: Clock,
        cost: KVCostModel,
        policy: EnginePolicy | None = None,
    ) -> None:
        self._profile = profile
        self._clock = clock
        self._cost = cost
        self._policy = policy if policy is not None else EnginePolicy()
        self._loaded: _Loaded | None = None

    # --- the five methods --------------------------------------------------

    async def describe(self) -> RunnerDescription:
        """Answerable before load: the manager checks it before granting bytes."""
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Idempotent, and refuses a digest it was not built for.

        Idempotent because a retried load must not double-count — the manager reserved weight
        bytes once, and a second load reporting them again makes the ledger wrong in the
        direction that kills the box.

        The digest check is not a formality. A runner that loads whatever it is handed means
        the manifest about to be reconciled describes a different artifact than the one in
        memory, and every capability the router then trusts belongs to the wrong model.
        """
        if self._loaded is not None:
            return Ok(self._loaded.result)

        if profile.digest != self._profile.description.digest:
            return Err(
                LoadError(failure=LoadFailure.MANIFEST_MISMATCH, code="digest_not_this_runner")
            )

        started_ns = self._clock.now_ns()
        if self._policy.load_ms > 0:
            await self._clock.sleep(self._policy.load_ms)

        result = LoadResult(
            description=self._profile.description,
            actual_bytes=self._profile.weight_bytes,
            load_ms=to_millis(Nanos(self._clock.now_ns() - started_ns)),
        )
        self._loaded = _Loaded(
            result=result,
            capacity=(
                profile.kv_pool_bytes if profile.kv_pool_bytes > 0 else self._profile.kv_capacity
            ),
            lease=profile.lease,
            fence=profile.fence,
            engine_args=profile.engine_args,
        )
        return Ok(result)

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Not ``async def``: the iterator is returned directly, as the ABI requires."""
        return self._execute(req, ctx)

    async def _execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream, charging KV, and stop the moment it should.

        The stream **always** ends with a chunk carrying a ``finish`` reason — including on
        cancellation, deadline and error. A client that has to distinguish "the iterator
        ended" from "the runner died" cannot, so the terminal chunk is the ABI's only
        completion signal.

        Cancellation and the deadline are checked **before the first chunk and before every
        chunk after it**. Checking only inside the loop body, as the earlier version did,
        means a request that was already cancelled still emits a token — the exact case
        ``a_pre_cancelled_request_does_no_work`` exists to catch, and a decode slot spent on
        an answer with no recipient.
        """
        loaded = self._loaded
        if loaded is None:
            # A caller bug, not a runtime condition: nothing dispatches to a runner that is
            # not READY. Raised rather than reported as an ERROR chunk, because a finish
            # reason would let the mistake look like a normal empty answer.
            raise ProtocolViolationError("execute() before load(): the runner holds no weights")

        if self._charge(loaded, req) is None:
            yield _final(0, FinishReason.ERROR)
            return

        budget = Tokens(min(int(self._policy.response_tokens), int(req.max_output_tokens)))
        emitted = Tokens(0)
        index = 0

        while emitted < budget:
            stop = self._interrupted(ctx)
            if stop is not None:
                yield _final(index, stop)
                return
            if self._policy.step_ms > 0:
                await self._clock.sleep(self._policy.step_ms)

            tokens = Tokens(min(int(self._policy.tokens_per_chunk), int(budget) - int(emitted)))
            emitted = Tokens(int(emitted) + int(tokens))
            last = emitted >= budget
            yield Chunk(
                sequence=index,
                text=FILLER[index % len(FILLER)],
                tokens=tokens,
                finish=self._reason(budget) if last else None,
            )
            index += 1
            if last:
                return

        # Reached when the caller allowed no output at all. The terminal chunk still exists,
        # and the interrupt is checked first so a zero-budget cancelled request says cancelled.
        stop = self._interrupted(ctx)
        yield _final(index, stop if stop is not None else self._reason(budget))

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Refused: the simulator computes nothing, so it embeds nothing."""
        del req, ctx
        raise ProtocolViolationError("this runner does not implement embed")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        """Refused: the simulator computes nothing, so it scores nothing."""
        del req, ctx
        raise ProtocolViolationError("this runner does not implement rerank")

    async def warmup(self, prompts: int) -> None:
        """Nothing to warm: the simulator has no first-request cost to pay."""
        del prompts

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Idempotent, and safe for a session never seen.

        Both are normal rather than exceptional: cancellation and the TTL sweeper race by
        design, so release runs twice for the same sequence routinely, and a cleanup path that
        raised on the second call would turn a race into an incident.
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
                step_latency_ms=self._policy.step_ms,
                bandwidth_bytes_per_step=Bytes(0),
            )
        used = Bytes(sum(int(value) for value in loaded.sequences.values()))
        active = len(loaded.sequences)
        return RunnerStats(
            kv_bytes_used=used,
            kv_bytes_capacity=loaded.capacity,
            active_sequences=active,
            batch_width=active,
            step_latency_ms=self._policy.step_ms,
            # KV re-read per decode step plus the active weights. The scheduler's latency
            # lever reads this, and a zero would make the bandwidth ledger unbuildable.
            bandwidth_bytes_per_step=Bytes(int(used) + int(self._profile.weight_bytes)),
        )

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

    def _reason(self, budget: Tokens) -> FinishReason:
        """``LENGTH`` when the caller's ceiling truncated the answer, ``STOP`` otherwise."""
        return FinishReason.LENGTH if budget < self._policy.response_tokens else FinishReason.STOP

    def _interrupted(self, ctx: RequestContext) -> FinishReason | None:
        """Cancellation first, then the deadline.

        Order matters for the record: a client that disconnected and a request that ran out of
        budget are different events, and by the time a deadline is noticed it is almost always
        also observable as a cancel.
        """
        if ctx.cancel.cancelled:
            return FinishReason.CANCELLED
        if ctx.deadline.expired(self._clock):
            return FinishReason.DEADLINE
        return None


def _final(sequence: int, reason: FinishReason) -> Chunk:
    """A terminal chunk carries no tokens.

    Non-zero tokens on a cancelled stream is what made
    ``a_pre_cancelled_request_does_no_work`` fail: the check asserts a request nobody is
    waiting for produced no output, and a token counted here is output.
    """
    return Chunk(sequence=sequence, text="", tokens=Tokens(0), finish=reason)


_: type[ModelRunner] = EngineRunner  # structural conformance check
