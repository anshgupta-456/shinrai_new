"""``NullRunner``: a complete runner that computes nothing.

Phase 1 has no engine, and a foundation with no runner at all cannot be exercised — the
load path, the residency machine, the KV accounting, admission, dispatch and the streaming
contract would all be untested code that happens to type-check. So this is a *real*
implementation of the five-method ABI whose only omission is inference itself: it accounts
for KV using the injected cost model, honours cancellation and deadlines mid-stream, tracks
sequences, frees them idempotently, and reports statistics that move.

Three properties are deliberate.

**It is honest.** There is no knob that makes it under-declare its memory, misdescribe its
capabilities, or ignore a cancel. A production artifact with a "lie about your footprint"
switch is a liability, and the quarantine and misdescription paths are exercised by the
scripted double in ``tests/fixtures/runners.py``, where lying is the entire purpose.

**It cannot compute its own capabilities.** Everything it reports comes from a
:class:`NullProfile` that ``bootstrap`` builds from the manifest. That is what keeps the
adapter free of model knowledge, and it is why ``describe()`` agrees with the manifest by
construction rather than by luck.

**It is slow only when asked.** The latency knobs exist because the scheduler needs a
runner that occupies time, and they are expressed in ``Millis`` on the injected clock, so a
test advances a :class:`~spark.common.clock.FakeClock` instead of sleeping.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Final

from spark.common.clock import Clock
from spark.common.context import RequestContext
from spark.common.errors import ConfigurationError, ProtocolViolationError
from spark.common.ids import LeaseId, ModelDigest, SessionId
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

FILLER: Final = ("spark", "null", "runner", "ok")
"""The emitted text, cycled.

Deterministic and unrelated to the prompt. Echoing the input back would be the obvious
choice and is the wrong one: it would put user content into every fixture, snapshot and
failure dump that this runner appears in, creating a content path with no owner in a
codebase whose privacy invariant is that content has exactly one.
"""

DEFAULT_RESPONSE_TOKENS: Final = Tokens(8)

type Resolver = Callable[[ModelDigest], "NullProfile | None"]
"""How :class:`NullRunnerFactory` turns a digest into a profile. Supplied by ``bootstrap``."""


@dataclass(frozen=True, slots=True)
class NullProfile:
    """What this runner will claim, and the terms it prices KV with.

    Assembled by ``bootstrap`` from a verified manifest — the adapter never reads one,
    because ``models`` and ``plugins`` are independent layers and a runner that could
    parse a manifest would soon be interpreting it.
    """

    description: RunnerDescription
    weight_bytes: Bytes
    """What ``load`` will report as actually used.

    The ABI requires ``actual_bytes`` to be measured rather than restated, and this runner
    is the one place that cannot comply, because it allocates nothing to measure. It
    therefore reports the declared figure exactly — which is also why reconciliation must
    never be proved against this runner: it agrees with every manifest by construction.
    """

    kv_spec: KVSpec
    """The two KV terms. Satisfied structurally by ``ModelManifest`` itself."""

    kv_capacity: Bytes
    """The KV pool this runner will pretend to own.

    Needed because ``ModelManager`` loads with ``kv_pool_bytes=0``: in Phase 1 the KV pool
    belongs to the budget manager and is granted per request, so a runner handed a
    dedicated pool at load time would be handed the *same* pool as every other runner. A
    grant in the :class:`LoadProfile` overrides this when a later phase starts making one.
    """

    def __post_init__(self) -> None:
        if self.weight_bytes <= 0:
            raise ConfigurationError("null runner weight_bytes must be positive")
        if self.kv_capacity <= 0:
            raise ConfigurationError("null runner kv_capacity must be positive")


@dataclass(frozen=True, slots=True)
class NullPolicy:
    """Simulated timing. Zero everywhere by default, so tests are instant."""

    load_ms: Millis = Millis(0)
    step_ms: Millis = Millis(0)
    """Delay per emitted chunk. The scheduler's ordering and fairness tests need a runner
    that occupies the loop for a known number of ticks."""

    tokens_per_chunk: Tokens = Tokens(1)
    response_tokens: Tokens = DEFAULT_RESPONSE_TOKENS
    """How many tokens it would like to emit. Clamped by the request's own ceiling, which
    is what makes ``FinishReason.LENGTH`` reachable."""

    def __post_init__(self) -> None:
        if self.tokens_per_chunk <= 0:
            raise ConfigurationError("tokens_per_chunk must be positive")
        if self.response_tokens < 0:
            raise ConfigurationError("response_tokens must not be negative")


@dataclass(slots=True)
class _Loaded:
    """State that exists only after a successful load. Absent means not loaded.

    A separate object rather than four nullable attributes: "loaded" is then a single
    check, and it is impossible to observe a half-loaded runner holding a lease with no
    capacity.
    """

    result: LoadResult
    capacity: Bytes
    lease: LeaseId
    fence: int
    sequences: dict[SessionId, Bytes] = field(default_factory=dict)


class NullRunner:
    """A ``ModelRunner`` that streams filler and accounts for it truthfully."""

    __slots__ = ("_clock", "_cost", "_loaded", "_policy", "_profile", "_released")

    def __init__(
        self,
        profile: NullProfile,
        clock: Clock,
        cost: KVCostModel,
        policy: NullPolicy | None = None,
    ) -> None:
        self._profile = profile
        self._clock = clock
        self._cost = cost
        self._policy = policy if policy is not None else NullPolicy()
        self._loaded: _Loaded | None = None
        self._released: set[SessionId] = set()

    # --- the five methods --------------------------------------------------

    async def describe(self) -> RunnerDescription:
        """Answerable before load, because the manager checks it before granting bytes."""
        return self._profile.description

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Idempotent, and refuses a digest that is not the one it was built for.

        Idempotent because a retried load must not double-count: the manager reserved
        weight bytes once, and a second load that reported them again would make the
        ledger wrong in the direction that kills the box. Returning the first result is
        also more honest than a second "measurement" of an allocation that never changed.
        """
        if self._loaded is not None:
            return Ok(self._loaded.result)

        if profile.digest != self._profile.description.digest:
            # The manager asked this process for a different artifact. Nothing about the
            # capabilities it is about to reconcile would describe what got loaded.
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
        )
        return Ok(result)

    async def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream filler, charging KV for the sequence and stopping the moment it should.

        The stream **always** ends with a chunk carrying a ``finish`` reason — including
        when it ends because of cancellation, a deadline, or exhausted KV. A client that
        has to distinguish "the iterator ended" from "the runner died" cannot, so the
        terminal chunk is the ABI's only completion signal.

        Cancellation and the deadline are re-checked before every chunk, which is this
        runner's interpretation of the ABI's "within one decode step". A runner that
        checked only at entry would hold KV for a client that has already gone.
        """
        loaded = self._loaded
        if loaded is None:
            # A caller bug, not a runtime condition: nothing dispatches to a runner that
            # is not READY. Raised rather than reported as an ERROR chunk, because a
            # finish reason would let the mistake look like a normal empty answer.
            raise ProtocolViolationError("execute() before load(): the runner holds no weights")

        charged = self._charge(loaded, req)
        if charged is None:
            yield self._final(0, FinishReason.ERROR)
            return

        emitted = Tokens(0)
        budget = self._budget(req)
        for index in range(self._chunks(budget)):
            stop = self._interrupted(ctx)
            if stop is not None:
                yield self._final(index, stop)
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
            if last:
                return

        # Reached only when the budget is zero: the caller allowed no output at all, and
        # the terminal chunk still has to exist.
        yield self._final(0, self._reason(budget))

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Refused: this runner serves a model that declares no embedding modality.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        vectors and no error cannot tell "this model does not embed" from "this text embedded
        to nothing".
        """
        del req, ctx
        raise ProtocolViolationError("this runner does not implement embed")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        """Refused: this runner serves a model that declares no rerank modality.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        scores and no error cannot tell "this model does not rerank" from "nothing was relevant".
        """
        del req, ctx
        raise ProtocolViolationError("this runner does not implement rerank")

    async def warmup(self, prompts: int) -> None:
        """Nothing to warm: this runner computes nothing, so there are no first-request costs."""
        del prompts

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Idempotent, and safe for a session it has never seen.

        Both cases are normal rather than exceptional: cancellation and the TTL sweeper
        race by design, so release is called twice for the same sequence routinely, and a
        cleanup path that raised on the second call would turn a race into an incident.
        """
        loaded = self._loaded
        freed = loaded.sequences.pop(session, Bytes(0)) if loaded is not None else Bytes(0)
        self._released.add(session)
        return ReleaseReceipt(
            session=session,
            freed_bytes=freed,
            zeroized=True,
            released_at_ns=self._clock.now_ns(),
        )

    async def stats(self) -> RunnerStats:
        """Cheap: the scheduler polls this every tick.

        Answerable before load — with a zero capacity, which reads as saturated, and is
        the correct thing for a runner holding no weights to say about its ability to
        accept a sequence.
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
        active = len(loaded.sequences)
        return RunnerStats(
            kv_bytes_used=Bytes(sum(int(value) for value in loaded.sequences.values())),
            kv_bytes_capacity=loaded.capacity,
            active_sequences=active,
            batch_width=active,
            step_latency_ms=self._policy.step_ms,
            bandwidth_bytes_per_step=Bytes(65536) if active > 0 else Bytes(0),
        )

    # --- internals ---------------------------------------------------------

    def _charge(self, loaded: _Loaded, req: ExecuteRequest) -> Bytes | None:
        """Price the sequence and record it, or refuse because the pool is full.

        Priced through the injected cost model rather than by a formula written here, so
        that the arithmetic the budget manager admits against and the arithmetic this
        runner occupies memory with are the same arithmetic. Two copies would drift, and
        the drift would look like an allocator bug.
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

    def _budget(self, req: ExecuteRequest) -> Tokens:
        """How many tokens will actually be emitted: what it wants, capped by what it may."""
        return Tokens(min(int(self._policy.response_tokens), int(req.max_output_tokens)))

    def _chunks(self, budget: Tokens) -> int:
        per_chunk = int(self._policy.tokens_per_chunk)
        return (int(budget) + per_chunk - 1) // per_chunk

    def _reason(self, budget: Tokens) -> FinishReason:
        """``LENGTH`` when the caller's ceiling truncated the answer, ``STOP`` otherwise."""
        return FinishReason.LENGTH if budget < self._policy.response_tokens else FinishReason.STOP

    def _interrupted(self, ctx: RequestContext) -> FinishReason | None:
        """Cancellation first, then the deadline.

        Order matters for the record: a client that disconnected and a request that ran out
        of budget are different events, and a deadline is almost always also observable as
        a cancel by the time it is noticed.
        """
        if ctx.cancel.cancelled:
            return FinishReason.CANCELLED
        if ctx.deadline.expired(self._clock):
            return FinishReason.DEADLINE
        return None

    @staticmethod
    def _final(sequence: int, reason: FinishReason) -> Chunk:
        return Chunk(sequence=sequence, text="", tokens=Tokens(0), finish=reason)


class NullRunnerFactory:
    """Builds a :class:`NullRunner` per digest. The Phase 1 ``RunnerFactory``.

    Takes a resolver rather than a mapping because models are discovered at runtime: a
    dictionary captured at boot would be empty, and a registry passed in directly would
    make ``plugins`` depend on ``models``, which the layering forbids for exactly this
    kind of convenience.

    An unresolvable digest raises rather than returning a runner that would fail at load.
    The manager is asking for something its own registry admitted; if that cannot be
    resolved here, the wiring is wrong and the load path is the wrong place to discover it.
    """

    __slots__ = ("_clock", "_cost", "_policy", "_resolve")

    def __init__(
        self,
        resolve: Resolver,
        clock: Clock,
        cost: KVCostModel,
        policy: NullPolicy | None = None,
    ) -> None:
        self._resolve = resolve
        self._clock = clock
        self._cost = cost
        self._policy = policy

    async def __call__(self, digest: ModelDigest) -> ModelRunner:
        profile = self._resolve(digest)
        if profile is None:
            raise ConfigurationError(f"no null-runner profile for digest {digest}")
        return NullRunner(profile, self._clock, self._cost, self._policy)
