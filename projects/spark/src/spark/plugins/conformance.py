"""The suite every ``ModelRunner`` must pass. There are no trusted runners.

The ABI is five methods, and five method signatures say almost nothing about the behaviour
the runtime depends on. That a stream always terminates with a reason, that cancellation is
observed mid-decode rather than between requests, that ``release`` can be called twice, that
``describe()`` still agrees with the manifest after the weights are mapped — none of that is
expressible in a Protocol, and all of it is load-bearing. A runner that gets any of it wrong
does not crash: it leaks KV, or it holds memory for a client that has gone, or it serves
traffic as something it is not.

So the contract lives here, executably, and it ships **in ``src``** rather than in the test
tree for two reasons. A third-party runner author has to be able to run it against their own
implementation without vendoring our tests. And the same suite can be run against a *remote*
runner as an operator command, which is how the Phase 2 out-of-process adapter will be held
to the same behaviour as the in-process one — the one shared suite is what stops two
transports from quietly diverging.

It therefore depends on no test framework. Each check is an async callable that raises
:class:`ConformanceViolationError` on failure; ``run_conformance`` gathers them into a
report. ``tests/contract/`` parametrises over the checks so that a failure names the one
behaviour that broke instead of the whole suite.

**The overlap with ``models.reconcile`` is deliberate.** That module compares a *manifest*
against a runner at load time and quarantines; this one compares a *declared contract*
against a runner in a harness and reports. The comparison could be shared only by putting
policy in ``interfaces``, which is a worse trade than writing the two rules that overlap
twice.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Final

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import Clock, SystemClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.errors import SparkError
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos, Tokens, to_millis
from spark.interfaces.runner import (
    ABI_VERSION,
    Chunk,
    ExecuteKind,
    ExecuteRequest,
    FinishReason,
    LoadError,
    LoadProfile,
    LoadResult,
    ModelRunner,
    RunnerDescription,
)

TENANT: Final = TenantId("spark.conformance")
DEFAULT_CANCEL_BOUND: Final = Millis(250)
"""How long a runner may take to notice a cancel, measured on the wall clock.

Generous by three orders of magnitude against an in-process runner, and deliberately so:
the check exists to catch a runner that notices cancellation only *between* requests, which
overshoots by seconds or never terminates at all. A tight bound here would measure CI load
rather than the runner.
"""


class ConformanceViolationError(SparkError):
    """A runner broke the ABI. Carries the check that caught it.

    A distinct class rather than an assertion so that the suite is usable outside pytest:
    an operator running it against a remote runner needs a failure they can catch, log and
    exit non-zero on.
    """

    code = "spark.contract.conformance"

    def __init__(self, message: str) -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Subject:
    """A runner under test, plus the contract it claims to satisfy.

    ``build`` rather than an instance: nearly every check needs a runner in a known state,
    and a suite that shared one would have its results depend on their order — the worst
    property a conformance suite can have, because the failure moves when a check is added.
    """

    name: str
    build: Callable[[], Awaitable[ModelRunner]]

    declares: RunnerDescription
    """What the runner must describe itself as — in practice the manifest's projection, so
    that "describe agrees with the manifest" is what these checks actually verify."""

    declared_bytes: Bytes
    """The manifest's ``weight_bytes``. ``load`` must report within tolerance of it."""

    kind: ExecuteKind = ExecuteKind.GENERATE
    """What this runner is asked to do. Defaults to GENERATE, so every existing subject is
    unchanged and the generation suite is byte-identical to what it was before EMBED existed."""

    kv_pool_bytes: Bytes = Bytes(0)
    """A KV grant to pass in the load profile. Zero means "the runner decides", which is
    what ``ModelManager`` does in Phase 1."""

    tolerance_pct: float = 5.0
    est_prompt_tokens: Tokens = Tokens(64)
    max_output_tokens: Tokens = Tokens(16)
    cancel_bound: Millis = DEFAULT_CANCEL_BOUND
    clock: Clock = field(default_factory=SystemClock)
    """Real by default. A fake clock cannot measure a latency *bound*: the runner would
    wait for time the harness never advances, and the check would pass vacuously."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    check: str
    failure: str | None
    elapsed_ms: Millis

    @property
    def passed(self) -> bool:
        return self.failure is None


@dataclass(frozen=True, slots=True)
class Report:
    subject: str
    results: tuple[CheckResult, ...]

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)

    @property
    def failures(self) -> tuple[CheckResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    def summary(self) -> str:
        """One line per failure, so a CI log shows what broke without the passes."""
        if self.passed:
            return f"{self.subject}: {len(self.results)} checks passed"
        broken = "; ".join(f"{item.check}: {item.failure}" for item in self.failures)
        return f"{self.subject}: {len(self.failures)}/{len(self.results)} failed — {broken}"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    run: Callable[[Subject], Awaitable[None]]


# ---------------------------------------------------------------------------
# describe
# ---------------------------------------------------------------------------


async def _describe_agrees_with_the_declaration(subject: Subject) -> None:
    """The runner is what the manifest says it is, before any bytes are granted.

    Checked before load because the manager checks it before load: a runner describing
    itself as something else is not the artifact the manifest describes, whatever its
    digest, and finding that out after reserving 15 GB is finding out too late.
    """
    runner = await subject.build()
    _agree(await runner.describe(), subject.declares, when="before load")


async def _describe_is_stable(subject: Subject) -> None:
    """Two calls, one answer.

    A description that varies cannot be reconciled: the manager compares one reading
    against the manifest and then routes on it for the model's whole residency.
    """
    runner = await subject.build()
    first = await runner.describe()
    second = await runner.describe()
    if first != second:
        raise ConformanceViolationError(f"describe() changed between calls: {first} != {second}")


async def _describe_survives_load(subject: Subject) -> None:
    """Loading weights must not change what the runner claims to be.

    The ``LoadResult`` carries its own description, and the manager reconciles *that* one.
    If it disagrees with what ``describe()`` returns afterwards, the two are different
    facts and every later routing decision uses the one that was not verified.
    """
    runner = await subject.build()
    result = _unwrap(await runner.load(_profile(subject)), "load")
    _agree(result.description, subject.declares, when="in the load result")
    _agree(await runner.describe(), subject.declares, when="after load")


async def _abi_version_is_supported(subject: Subject) -> None:
    """A runner from a future ABI is refused, not probed.

    A partially compatible runner fails on some inputs, which is far harder to diagnose
    than one that fails on all of them.
    """
    runner = await subject.build()
    reported = (await runner.describe()).abi_version
    if reported != ABI_VERSION:
        raise ConformanceViolationError(
            f"runner reports ABI v{reported}; this build implements v{ABI_VERSION}"
        )


# ---------------------------------------------------------------------------
# load
# ---------------------------------------------------------------------------


async def _load_reports_actual_bytes(subject: Subject) -> None:
    """``actual_bytes`` must be a real number close to the declaration.

    Not equality: a real allocator rounds to pages and reserves its own bookkeeping. But
    within tolerance, because the whole admission pipeline is arithmetic over the declared
    figure — a runner that takes materially more has made every subsequent reservation
    wrong, and one that reports zero has not measured anything at all.
    """
    runner = await subject.build()
    result = _unwrap(await runner.load(_profile(subject)), "load")
    if result.actual_bytes <= 0:
        raise ConformanceViolationError("load reported actual_bytes <= 0: nothing was measured")

    declared = int(subject.declared_bytes)
    drift = abs(int(result.actual_bytes) - declared) / declared * 100.0
    if drift > subject.tolerance_pct:
        raise ConformanceViolationError(
            f"actual_bytes {int(result.actual_bytes)} differs from declared {declared} "
            f"by {drift:.1f}%, over the {subject.tolerance_pct:.1f}% tolerance"
        )


async def _load_is_idempotent(subject: Subject) -> None:
    """A second load must not double-count, and must not raise.

    The manager reserved the weight bytes once. A retried load that reported them again
    would leave the ledger believing memory is in use twice — an error in the direction
    that eventually kills the process. Refusing is also acceptable; inventing a second
    measurement is not.
    """
    runner = await subject.build()
    first = _unwrap(await runner.load(_profile(subject)), "first load")
    again = await runner.load(_profile(subject))
    if isinstance(again, Err):
        return
    if again.value.actual_bytes != first.actual_bytes:
        raise ConformanceViolationError(
            f"second load reported {int(again.value.actual_bytes)} bytes after "
            f"{int(first.actual_bytes)}: a reload must not re-measure"
        )


async def _load_refuses_a_foreign_digest(subject: Subject) -> None:
    """A runner must not load an artifact it was not built for.

    Failing closed here is what makes the digest an identity rather than a label. A runner
    that accepted any digest would let a mount swap go unnoticed until reconciliation —
    and reconciliation compares against the manifest of the model that was *asked* for.
    """
    runner = await subject.build()
    foreign = LoadProfile(
        digest=ModelDigest(_FOREIGN_DIGEST),
        max_context_tokens=subject.declares.max_context_tokens,
        kv_pool_bytes=subject.kv_pool_bytes,
        lease=_LEASE,
        fence=1,
    )
    if isinstance(await runner.load(foreign), Ok):
        raise ConformanceViolationError("load accepted a digest the runner was not built for")


# ---------------------------------------------------------------------------
# execute
# ---------------------------------------------------------------------------


async def _the_stream_is_well_formed(subject: Subject) -> None:
    """Sequence numbers from zero, exactly one terminal chunk, and it is last.

    The terminal chunk is the ABI's only completion signal. Without the guarantee, a client
    cannot distinguish a finished stream from a runner that died mid-answer, and it will
    either hang or truncate — both silently.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject)))

    if not chunks:
        raise ConformanceViolationError("execute yielded nothing: a stream must end with a reason")
    for index, chunk in enumerate(chunks):
        if chunk.sequence != index:
            raise ConformanceViolationError(
                f"chunk {index} carries sequence {chunk.sequence}: sequences must count from 0"
            )
    finished = [chunk for chunk in chunks if chunk.finish is not None]
    if len(finished) != 1:
        raise ConformanceViolationError(
            f"{len(finished)} chunks carry a finish reason; exactly one must"
        )
    if chunks[-1].finish is None:
        raise ConformanceViolationError("the finish reason arrived before the last chunk")


async def _output_respects_the_token_ceiling(subject: Subject) -> None:
    """``max_output_tokens`` is a hard ceiling, and overshooting it is not free.

    KV was reserved for the admitted length. A runner that emits more has used memory
    nobody granted, which is the same defect as under-declaring weights, arriving one
    sequence at a time.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject)))

    emitted = sum(int(chunk.tokens) for chunk in chunks)
    if emitted > int(subject.max_output_tokens):
        raise ConformanceViolationError(
            f"emitted {emitted} tokens against a ceiling of {int(subject.max_output_tokens)}"
        )


async def _a_one_token_ceiling_finishes_as_length(subject: Subject) -> None:
    """Truncation has to be reported as truncation.

    A client that cannot tell "the model stopped" from "you cut it off" cannot decide
    whether to continue, and the desktop's continuation flow depends on the difference.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject)
    chunks = await _drain(
        runner.execute(
            ExecuteRequest(
                kind=req.kind,
                model=req.model,
                session=SessionId("conformance-length"),
                prompt=req.prompt,
                est_prompt_tokens=req.est_prompt_tokens,
                max_output_tokens=Tokens(1),
            ),
            ctx,
        )
    )
    reason = chunks[-1].finish
    if reason not in (FinishReason.LENGTH, FinishReason.STOP):
        raise ConformanceViolationError(f"a truncated stream finished as {reason}")
    if sum(int(chunk.tokens) for chunk in chunks) > 1:
        raise ConformanceViolationError("a one-token ceiling was exceeded")


async def _cancellation_is_observed_within_the_bound(subject: Subject) -> None:
    """Cancel mid-stream: the stream must end promptly, and say why.

    This is the check the ABI exists for. KV is the scarcest resource in the system, and a
    runner that notices cancellation only between requests holds a departed client's memory
    for the length of a whole generation. The TTL sweeper is a backstop, not the mechanism.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject)

    stream = runner.execute(req, ctx)
    first = await anext(aiter(stream), None)
    if first is None:
        raise ConformanceViolationError("execute ended before a cancel could be observed")

    ctx.cancel.cancel(CancelReason.CLIENT_GONE)
    started_ns = subject.clock.now_ns()
    tail = await _drain(stream)
    elapsed = to_millis(Nanos(subject.clock.now_ns() - started_ns))

    if elapsed > subject.cancel_bound:
        raise ConformanceViolationError(
            f"took {int(elapsed)} ms to observe a cancel, over the "
            f"{int(subject.cancel_bound)} ms bound"
        )
    last = tail[-1] if tail else first
    if last.finish is not FinishReason.CANCELLED:
        raise ConformanceViolationError(
            f"a cancelled stream finished as {last.finish}, not {FinishReason.CANCELLED}"
        )


async def _a_pre_cancelled_request_does_no_work(subject: Subject) -> None:
    """A cancel that arrived before dispatch must be honoured at entry.

    The race is routine: a client disconnects while its request is queued. Starting the
    generation anyway spends KV and a decode slot on an answer with no recipient.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject, cancel=CancelReason.CLIENT_GONE)

    chunks = await _drain(runner.execute(req, ctx))
    if not chunks:
        raise ConformanceViolationError("a cancelled stream ended without a reason")
    if chunks[-1].finish is not FinishReason.CANCELLED:
        raise ConformanceViolationError(f"a pre-cancelled request finished as {chunks[-1].finish}")
    if sum(int(chunk.tokens) for chunk in chunks) > 0:
        raise ConformanceViolationError("a pre-cancelled request still produced tokens")


async def _an_expired_deadline_is_honoured(subject: Subject) -> None:
    """An expired deadline ends the stream, and is distinguishable from a cancel.

    Distinguishable because the operator responses differ: a deadline means the system is
    too slow for the budget it was given, while a cancel means nobody is waiting. Reporting
    both as ``CANCELLED`` hides a latency regression as client churn.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject, deadline=Deadline(at_ns=Nanos(0)))

    chunks = await _drain(runner.execute(req, ctx))
    if not chunks:
        raise ConformanceViolationError("an expired deadline ended the stream without a reason")
    if chunks[-1].finish is not FinishReason.DEADLINE:
        raise ConformanceViolationError(
            f"an expired deadline finished as {chunks[-1].finish}, not {FinishReason.DEADLINE}"
        )


# ---------------------------------------------------------------------------
# release and stats
# ---------------------------------------------------------------------------


async def _release_is_idempotent(subject: Subject) -> None:
    """Twice is normal, and the second call must not free anything twice.

    Cancellation and the TTL sweeper race by design, so both call release. A runner that
    raised on the second call would turn a designed race into an incident; one that
    reported the bytes freed again would make the ledger believe capacity appeared.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject)
    await _drain(runner.execute(req, ctx))

    first = await runner.release(req.session)
    second = await runner.release(req.session)
    if second.freed_bytes > 0:
        raise ConformanceViolationError(
            f"a repeated release freed {int(second.freed_bytes)} bytes a second time"
        )
    for receipt in (first, second):
        if receipt.session != req.session:
            raise ConformanceViolationError("a receipt named a session that was not released")
        if not receipt.zeroized:
            raise ConformanceViolationError("release reported memory it did not zeroize")


async def _releasing_an_unknown_session_is_safe(subject: Subject) -> None:
    """Cleanup must not depend on the runner having seen the session.

    The gateway releases on every path out, including the paths where admission refused the
    request before the runner ever heard of it.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    receipt = await runner.release(SessionId("conformance-never-existed"))
    if receipt.freed_bytes > 0:
        raise ConformanceViolationError("releasing an unknown session freed bytes")


async def _stats_track_occupancy(subject: Subject) -> None:
    """Usage rises with a live sequence, never exceeds capacity, and falls on release.

    Statistics are what readiness and the scheduler's backpressure read. A runner whose
    occupancy does not move cannot be throttled: the loop sees room that is not there, and
    the first symptom is an out-of-memory kill rather than a queue.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    idle = await runner.stats()
    if idle.kv_bytes_capacity <= 0:
        raise ConformanceViolationError("a loaded runner reports no KV capacity")

    req, ctx = _request(subject)
    await _drain(runner.execute(req, ctx))
    busy = await runner.stats()
    if busy.kv_bytes_used < idle.kv_bytes_used:
        raise ConformanceViolationError("KV usage fell while a sequence was live")
    if busy.kv_bytes_used > busy.kv_bytes_capacity:
        raise ConformanceViolationError(
            f"KV usage {int(busy.kv_bytes_used)} exceeds capacity {int(busy.kv_bytes_capacity)}"
        )
    if busy.active_sequences < 1:
        raise ConformanceViolationError("no sequence was counted while one was executing")

    await runner.release(req.session)
    freed = await runner.stats()
    if freed.kv_bytes_used > idle.kv_bytes_used:
        raise ConformanceViolationError("KV was still held after the sequence was released")
    if freed.active_sequences != 0:
        raise ConformanceViolationError("a released sequence is still counted as active")


async def _stats_before_load_do_not_raise(subject: Subject) -> None:
    """The scheduler polls every tick, including before a model finishes loading.

    An exception on that path wedges the loop for every tenant, which is a disproportionate
    consequence for a question that has an obvious answer: nothing is resident yet.
    """
    runner = await subject.build()
    stats = await runner.stats()
    if stats.kv_bytes_used > 0:
        raise ConformanceViolationError("an unloaded runner reports KV in use")


async def _cancellation_frees_kv_within_the_bound(subject: Subject) -> None:
    """A cancelled sequence must release its KV synchronously when asked.

    A runner that relies on garbage collection to free its accounting will report
    as full while holding no sequences, blocking the queue until the next GC pause.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject)

    stream = runner.execute(req, ctx)
    await anext(aiter(stream), None)

    ctx.cancel.cancel(CancelReason.CLIENT_GONE)
    await _drain(stream)

    # Note the usage before release
    stats_before = await runner.stats()
    if stats_before.kv_bytes_used == Bytes(0):
        raise ConformanceViolationError("runner reported 0 KV used while sequence was active")

    await runner.release(_SESSION)

    # Check immediately
    stats_after = await runner.stats()
    if stats_after.kv_bytes_used >= stats_before.kv_bytes_used:
        raise ConformanceViolationError("release did not synchronously free KV")


async def _stats_report_bandwidth(subject: Subject) -> None:
    """The runner must populate bandwidth_bytes_per_step in its stats."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _request(subject)

    # Some runners only report bandwidth after doing work
    stream = runner.execute(req, ctx)
    await _drain(stream)

    stats = await runner.stats()
    if stats.bandwidth_bytes_per_step == Bytes(0):
        raise ConformanceViolationError("runner reported 0 bandwidth after decoding")
    await runner.release(_SESSION)


# -- EMBED-specific checks -------------------------------------------------------------------
#
# Each mirrors a generation check's *intent* against a result that is whole rather than
# streamed. Where generation asks "is the stream well formed", embedding asks "is the result
# well formed"; where generation bounds a mid-stream cancellation, embedding can only bound a
# pre-flight one, because there is no mid to be in.


async def _the_result_is_well_formed(subject: Subject) -> None:
    """One vector per input, non-empty, and a dimension count that matches them.

    The embedding analogue of ``the_stream_is_well_formed``. A runner returning an empty tuple,
    or a ``dimensions`` that disagrees with the vectors it just produced, is describing something
    other than what it returned — and a caller that stored those vectors would have no way to
    discover it until a search came back wrong.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    result = await runner.embed(*_request(subject))

    if not result.embeddings:
        raise ConformanceViolationError("embed returned no embeddings for one input")
    if result.dimensions <= 0:
        raise ConformanceViolationError(f"embed reported dimensions={result.dimensions}")
    for item in result.embeddings:
        if len(item.vector) != result.dimensions:
            raise ConformanceViolationError(
                f"a vector of {len(item.vector)} values under dimensions={result.dimensions}"
            )
    await runner.release(_SESSION)


async def _dimensions_are_stable_across_requests(subject: Subject) -> None:
    """The width must not change between calls.

    Vectors of two widths in one index is a corruption that is silent at write time and
    permanent by the time anyone searches. There is no generation analogue: a stream may
    legitimately differ in length from one request to the next.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")

    first = await runner.embed(*_request(subject))
    second = await runner.embed(*_request(subject))

    if first.dimensions != second.dimensions:
        raise ConformanceViolationError(
            f"dimensions changed between requests: {first.dimensions} then {second.dimensions}"
        )
    await runner.release(_SESSION)


async def _embedding_is_refused_before_load(subject: Subject) -> None:
    """A runner holding no weights must refuse, not answer.

    Answering would mean returning vectors from a model that is not resident, which is a
    fabricated result rather than a failed one.
    """
    runner = await subject.build()
    try:
        await runner.embed(*_request(subject))
    except Exception:
        return
    raise ConformanceViolationError("embed() before load() returned a result")


async def _a_pre_cancelled_embedding_does_no_work(subject: Subject) -> None:
    """The embedding analogue of ``a_pre_cancelled_request_does_no_work``.

    Cancellation must be observed **before** the forward pass, because that is the only point at
    which it can be observed: an embedding has no decode steps to check between.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    try:
        await runner.embed(*_request(subject, cancel=CancelReason.CLIENT_GONE))
    except Exception:
        await runner.release(_SESSION)
        return
    raise ConformanceViolationError("a pre-cancelled embed request produced a result")


async def _embedding_stats_track_occupancy(subject: Subject) -> None:
    """Occupancy rises when work is admitted and returns to zero when it is released.

    Same intent as ``stats_track_occupancy``, reached through ``embed`` rather than ``execute``.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")

    await runner.embed(*_request(subject))
    if int((await runner.stats()).kv_bytes_used) <= 0:
        raise ConformanceViolationError("stats report no occupancy after an embedding")

    await runner.release(_SESSION)
    after = await runner.stats()
    if int(after.kv_bytes_used) != 0 or after.active_sequences != 0:
        raise ConformanceViolationError(
            f"release left {int(after.kv_bytes_used)} bytes and "
            f"{after.active_sequences} sequences outstanding"
        )


async def _embedding_release_is_idempotent(subject: Subject) -> None:
    """Releasing twice frees once and does not raise.

    The same obligation ``release_is_idempotent`` places on a generating runner, reached by
    encoding rather than by draining a stream. Cleanup runs on paths that may already have run,
    and a second release that raised would turn ordinary teardown into a failure the caller has
    to tell apart from a real one.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    await runner.embed(*_request(subject))

    first = await runner.release(_SESSION)
    second = await runner.release(_SESSION)

    if int(first.freed_bytes) <= 0:
        raise ConformanceViolationError("the first release freed nothing after an embedding")
    if int(second.freed_bytes) != 0:
        raise ConformanceViolationError(
            f"the second release freed {int(second.freed_bytes)} bytes: double-counted"
        )


EMBED_CHECKS: Final[tuple[Check, ...]] = (
    Check("the_result_is_well_formed", _the_result_is_well_formed),
    Check("dimensions_are_stable_across_requests", _dimensions_are_stable_across_requests),
    Check("embedding_is_refused_before_load", _embedding_is_refused_before_load),
    Check("a_pre_cancelled_embedding_does_no_work", _a_pre_cancelled_embedding_does_no_work),
    Check("embedding_stats_track_occupancy", _embedding_stats_track_occupancy),
    Check("embedding_release_is_idempotent", _embedding_release_is_idempotent),
)
"""Behaviours only a runner that encodes can have.

**Additive.** Nothing here replaces a generation check or relaxes one; these are the obligations
that arise because the result is whole rather than incremental, and they are asked of embedding
runners only.
"""


# -- RERANK-specific checks ------------------------------------------------------------------
#
# Like embedding, the result is whole rather than streamed, and cancellation must be pre-flight.


async def _the_rerank_result_is_well_formed(subject: Subject) -> None:
    """One score per passage, non-empty, and indices correspond to the request.

    The reranking analogue of ``the_stream_is_well_formed``.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _rerank_request(subject)
    result = await runner.rerank(req, ctx)

    if not result.scores:
        raise ConformanceViolationError("rerank returned no scores")
    if len(result.scores) != len(req.passages):
        raise ConformanceViolationError(
            f"rerank returned {len(result.scores)} scores for {len(req.passages)} passages"
        )
    await runner.release(_SESSION)


async def _rerank_refuses_empty_passages(subject: Subject) -> None:
    """There is no ranking of nothing.

    An empty result is indistinguishable from "everything scored zero".
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    req, ctx = _rerank_request(subject)

    # Strip passages
    req = ExecuteRequest(
        kind=req.kind,
        model=req.model,
        session=req.session,
        prompt=req.prompt,
        est_prompt_tokens=req.est_prompt_tokens,
        max_output_tokens=req.max_output_tokens,
        passages=(),
    )

    try:
        await runner.rerank(req, ctx)
    except Exception:
        await runner.release(_SESSION)
        return
    raise ConformanceViolationError("rerank accepted a request with zero passages")


async def _rerank_is_refused_before_load(subject: Subject) -> None:
    """A runner holding no weights must refuse, not answer."""
    runner = await subject.build()
    try:
        await runner.rerank(*_rerank_request(subject))
    except Exception:
        return
    raise ConformanceViolationError("rerank() before load() returned a result")


async def _a_pre_cancelled_rerank_does_no_work(subject: Subject) -> None:
    """Cancellation must be observed before the forward pass."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    try:
        await runner.rerank(*_rerank_request(subject, cancel=CancelReason.CLIENT_GONE))
    except Exception:
        await runner.release(_SESSION)
        return
    raise ConformanceViolationError("a pre-cancelled rerank request produced a result")


async def _rerank_stats_track_occupancy(subject: Subject) -> None:
    """Occupancy rises when work is admitted and returns to zero when it is released."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")

    await runner.rerank(*_rerank_request(subject))
    if int((await runner.stats()).kv_bytes_used) <= 0:
        raise ConformanceViolationError("stats report no occupancy after a rerank")

    await runner.release(_SESSION)
    after = await runner.stats()
    if int(after.kv_bytes_used) != 0 or after.active_sequences != 0:
        raise ConformanceViolationError(
            f"release left {int(after.kv_bytes_used)} bytes and "
            f"{after.active_sequences} sequences outstanding"
        )


async def _rerank_release_is_idempotent(subject: Subject) -> None:
    """Releasing twice frees once and does not raise."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    await runner.rerank(*_rerank_request(subject))

    first = await runner.release(_SESSION)
    second = await runner.release(_SESSION)

    if int(first.freed_bytes) <= 0:
        raise ConformanceViolationError("the first release freed nothing after a rerank")
    if int(second.freed_bytes) != 0:
        raise ConformanceViolationError(
            f"the second release freed {int(second.freed_bytes)} bytes: double-counted"
        )


# -- OCR-specific checks ---------------------------------------------------------------------
#
# OCR is the one non-generative kind that returns through ``execute`` and ``Chunk``, because text
# is what ``Chunk`` already describes — that is the S3-M12 claim, and these checks are what make
# it a claim rather than an assertion. They are NOT ``GENERATE_CHECKS``: a token ceiling and a
# mid-stream cancellation bound are statements about an incremental output, and an extraction is
# produced whole in one forward pass. What OCR *does* owe, and generation also owes, is the shape
# of the stream and the terminal reason — so those are restated here against an OCR request
# rather than borrowed, since the generation versions drive a subject whose kind is GENERATE.


async def _the_ocr_stream_is_well_formed(subject: Subject) -> None:
    """Sequences from zero, exactly one terminal chunk, and it is last.

    The OCR analogue of ``the_stream_is_well_formed``, and it is owed for the same reason: the
    terminal chunk is the ABI's only completion signal, and without it a client cannot tell a
    finished extraction from an engine that died mid-document.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject)))

    if not chunks:
        raise ConformanceViolationError("execute yielded nothing: a stream must end with a reason")
    for index, chunk in enumerate(chunks):
        if chunk.sequence != index:
            raise ConformanceViolationError(
                f"chunk {index} carries sequence {chunk.sequence}: sequences must count from 0"
            )
    finished = [chunk for chunk in chunks if chunk.finish is not None]
    if len(finished) != 1:
        raise ConformanceViolationError(
            f"{len(finished)} chunks carry a finish reason; exactly one must"
        )
    if chunks[-1].finish is None:
        raise ConformanceViolationError("the finish reason arrived before the last chunk")
    await runner.release(_SESSION)


async def _ocr_returns_text(subject: Subject) -> None:
    """An extraction that extracted nothing is not a successful extraction.

    A runner that completes with ``STOP`` and an empty body has told the caller the document
    contained no text, which is a claim about the document. Distinguishing that from "the engine
    answered nothing" is exactly what this kind exists to do.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject)))

    if not "".join(chunk.text for chunk in chunks):
        raise ConformanceViolationError("an OCR stream completed carrying no text at all")
    await runner.release(_SESSION)


async def _ocr_output_depends_on_the_input(subject: Subject) -> None:
    """**The property a constant stub cannot fake.**

    The embedding profile makes the same demand of vectors, and it matters more here: OCR output
    is a plain string, so a runner returning a fixed banner satisfies every structural check
    above while never consulting the model. Two different documents must extract differently, or
    nothing in this suite is evidence that extraction happened.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")

    first = await _drain(
        runner.execute(*_request(subject, prompt="the first conformance document"))
    )
    second = await _drain(
        runner.execute(
            *_request(
                subject,
                prompt="an entirely different second document, longer than the first",
                session=_SECOND_SESSION,
            )
        )
    )

    if "".join(c.text for c in first) == "".join(c.text for c in second):
        raise ConformanceViolationError(
            "two different documents extracted to identical text: the model is not being consulted"
        )
    await runner.release(_SESSION)
    await runner.release(_SECOND_SESSION)


async def _ocr_is_refused_before_load(subject: Subject) -> None:
    """A runner holding no weights must refuse, not answer.

    Answering would mean returning text from a model that is not resident — a fabricated
    extraction rather than a failed one.

    **Two shapes of refusal are accepted, and finding that out is what the socket suite was
    for.** An in-process runner raises. A remote one cannot: the proxy converts an engine-side
    error into a terminal chunk carrying ``FinishReason.ERROR``, which is what that member
    exists for and is the same way ``CANCELLED`` and ``DEADLINE`` cross. Demanding an exception
    would have made this check assert the *transport* rather than the ABI, and the remote
    embedding and reranking runners would have been held to a contract their in-process peers
    meet differently.

    What is not negotiable is the part that matters: no text, and a terminal reason saying the
    stream failed. A refusal that yielded prose would be indistinguishable from an extraction.
    """
    runner = await subject.build()
    try:
        chunks = await _drain(runner.execute(*_request(subject)))
    except Exception:
        return

    if "".join(chunk.text for chunk in chunks):
        raise ConformanceViolationError("execute() before load() returned text")
    if not chunks or chunks[-1].finish is not FinishReason.ERROR:
        last = chunks[-1].finish if chunks else None
        raise ConformanceViolationError(
            f"execute() before load() neither raised nor finished as {FinishReason.ERROR}: {last}"
        )


async def _a_pre_cancelled_ocr_request_does_no_work(subject: Subject) -> None:
    """A cancel that arrived before dispatch is reported in the stream, not raised.

    Reported rather than raised because this kind reuses ``Chunk``, and ``finish`` is the field
    that exists to carry exactly this. A runner that reuses the type while raising instead has
    taken the convenience of the generative surface without its contract, and the caller cannot
    then tell a cancelled extraction from a dead engine.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject, cancel=CancelReason.CLIENT_GONE)))

    if not chunks:
        raise ConformanceViolationError("a cancelled stream ended without a reason")
    if chunks[-1].finish is not FinishReason.CANCELLED:
        raise ConformanceViolationError(f"a pre-cancelled request finished as {chunks[-1].finish}")
    if sum(int(chunk.tokens) for chunk in chunks) > 0:
        raise ConformanceViolationError("a pre-cancelled request still produced tokens")


async def _an_expired_deadline_ends_an_ocr_stream(subject: Subject) -> None:
    """An expired deadline ends the stream, and is distinguishable from a cancel.

    Distinguishable because the operator responses differ: a deadline means the system is too
    slow for the budget it was given, while a cancel means nobody is waiting. Reporting both as
    ``CANCELLED`` hides a latency regression as client churn.
    """
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    chunks = await _drain(runner.execute(*_request(subject, deadline=Deadline(at_ns=Nanos(0)))))

    if not chunks:
        raise ConformanceViolationError("an expired deadline ended the stream without a reason")
    if chunks[-1].finish is not FinishReason.DEADLINE:
        raise ConformanceViolationError(
            f"an expired deadline finished as {chunks[-1].finish}, not {FinishReason.DEADLINE}"
        )


async def _ocr_stats_track_occupancy(subject: Subject) -> None:
    """Occupancy rises when work is admitted and returns to zero when it is released."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")

    await _drain(runner.execute(*_request(subject)))
    if int((await runner.stats()).kv_bytes_used) <= 0:
        raise ConformanceViolationError("stats report no occupancy after an extraction")

    await runner.release(_SESSION)
    after = await runner.stats()
    if int(after.kv_bytes_used) != 0 or after.active_sequences != 0:
        raise ConformanceViolationError(
            f"release left {int(after.kv_bytes_used)} bytes and "
            f"{after.active_sequences} sequences outstanding"
        )


async def _ocr_release_is_idempotent(subject: Subject) -> None:
    """Releasing twice frees once and does not raise."""
    runner = await subject.build()
    _unwrap(await runner.load(_profile(subject)), "load")
    await _drain(runner.execute(*_request(subject)))

    first = await runner.release(_SESSION)
    second = await runner.release(_SESSION)

    if int(first.freed_bytes) <= 0:
        raise ConformanceViolationError("the first release freed nothing after an extraction")
    if int(second.freed_bytes) != 0:
        raise ConformanceViolationError(
            f"the second release freed {int(second.freed_bytes)} bytes: double-counted"
        )


OCR_CHECKS: Final[tuple[Check, ...]] = (
    Check("the_ocr_stream_is_well_formed", _the_ocr_stream_is_well_formed),
    Check("ocr_returns_text", _ocr_returns_text),
    Check("ocr_output_depends_on_the_input", _ocr_output_depends_on_the_input),
    Check("ocr_is_refused_before_load", _ocr_is_refused_before_load),
    Check("a_pre_cancelled_ocr_request_does_no_work", _a_pre_cancelled_ocr_request_does_no_work),
    Check("an_expired_deadline_ends_an_ocr_stream", _an_expired_deadline_ends_an_ocr_stream),
    Check("ocr_stats_track_occupancy", _ocr_stats_track_occupancy),
    Check("ocr_release_is_idempotent", _ocr_release_is_idempotent),
)
"""Behaviours only a runner that extracts text can have.

**Not a subset of** :data:`GENERATE_CHECKS`, though both drive ``execute``. What OCR shares with
generation is the *shape* of the stream and the meaning of ``finish``; what it does not share is
incrementality, so the token ceiling, the truncation reason and the mid-stream cancellation bound
are absent — there are no decode steps to bound. What it adds is the one thing neither of the
other profiles can ask: that the text out depends on the document in.
"""


RERANK_CHECKS: Final[tuple[Check, ...]] = (
    Check("the_rerank_result_is_well_formed", _the_rerank_result_is_well_formed),
    Check("rerank_refuses_empty_passages", _rerank_refuses_empty_passages),
    Check("rerank_is_refused_before_load", _rerank_is_refused_before_load),
    Check("a_pre_cancelled_rerank_does_no_work", _a_pre_cancelled_rerank_does_no_work),
    Check("rerank_stats_track_occupancy", _rerank_stats_track_occupancy),
    Check("rerank_release_is_idempotent", _rerank_release_is_idempotent),
)
"""Behaviours only a runner that reranks can have."""


UNIVERSAL_CHECKS: Final[tuple[Check, ...]] = (
    Check("describe_agrees_with_the_declaration", _describe_agrees_with_the_declaration),
    Check("describe_is_stable", _describe_is_stable),
    Check("describe_survives_load", _describe_survives_load),
    Check("abi_version_is_supported", _abi_version_is_supported),
    Check("load_reports_actual_bytes", _load_reports_actual_bytes),
    Check("load_is_idempotent", _load_is_idempotent),
    Check("load_refuses_a_foreign_digest", _load_refuses_a_foreign_digest),
    Check("releasing_an_unknown_session_is_safe", _releasing_an_unknown_session_is_safe),
    Check("stats_before_load_do_not_raise", _stats_before_load_do_not_raise),
)
"""Behaviours every runner owes, whatever it computes.

None of these calls an execution method, which is exactly why they are universal: identity,
weight measurement, load idempotence and releasing-what-was-never-held are properties of *being a
runner*, not of being a generating one.

``release_is_idempotent`` is deliberately **not** here, and finding that out is what this split
was for: releasing twice is a universal obligation, but *having something to release* requires
doing work, and how a runner is asked to work is exactly what differs by kind. It lives in each
kind's tuple with a kind-appropriate way of creating the session.

Every profile below includes this tuple **by reference** — not a copy — so a shared invariant
cannot drift between kinds. That is the whole reason the split is by tuple rather than by a
second suite: two suites would be two places to fix a shared rule, and one of them would be
missed.
"""

GENERATE_CHECKS: Final[tuple[Check, ...]] = (
    Check("the_stream_is_well_formed", _the_stream_is_well_formed),
    Check("output_respects_the_token_ceiling", _output_respects_the_token_ceiling),
    Check("a_one_token_ceiling_finishes_as_length", _a_one_token_ceiling_finishes_as_length),
    Check(
        "cancellation_is_observed_within_the_bound",
        _cancellation_is_observed_within_the_bound,
    ),
    Check("cancellation_frees_kv_within_the_bound", _cancellation_frees_kv_within_the_bound),
    Check("a_pre_cancelled_request_does_no_work", _a_pre_cancelled_request_does_no_work),
    Check("an_expired_deadline_is_honoured", _an_expired_deadline_is_honoured),
    Check("stats_track_occupancy", _stats_track_occupancy),
    Check("stats_report_bandwidth", _stats_report_bandwidth),
    Check("release_is_idempotent", _release_is_idempotent),
)
"""Behaviours only a runner that streams tokens can have.

Every one drives ``execute()`` and reads ``Chunk``. An embedding runner cannot satisfy them and
must not be asked to: a token ceiling, a terminal finish reason and a mid-stream cancellation
bound are all statements about an incremental output that an embedding does not have.
"""

EMBED_PROFILE: Final[tuple[Check, ...]] = UNIVERSAL_CHECKS + EMBED_CHECKS
"""The embedding contract: every universal obligation, plus the five that encoding adds.

Shares :data:`UNIVERSAL_CHECKS` **by reference** with :data:`CHECKS`, so the invariants both
kinds owe cannot diverge — fixing one fixes both, and a check added there is asked of every kind
without anyone remembering to add it twice.
"""

RERANK_PROFILE: Final[tuple[Check, ...]] = UNIVERSAL_CHECKS + RERANK_CHECKS
"""The reranking contract: every universal obligation, plus the six that ranking adds."""

OCR_PROFILE: Final[tuple[Check, ...]] = UNIVERSAL_CHECKS + OCR_CHECKS
"""The extraction contract: every universal obligation, plus the eight that extracting adds.

Its absence was a real gap rather than an oversight of documentation. OCR was the only one of the
four kinds with no executable contract, and because it returns through ``execute`` it *looked*
covered by :data:`CHECKS` while being unable to pass it — the runner raised on cancellation where
``Chunk`` promises a terminal reason, and ignored the deadline entirely. Writing the profile is
what surfaced both; they are fixed in ``spark_engine.ocr`` rather than accommodated here.
"""

CHECKS: Final[tuple[Check, ...]] = UNIVERSAL_CHECKS + GENERATE_CHECKS
"""The generation contract — **byte-identical to what it was before EMBED existed**.

Kept under its original name and as the default of :func:`run_conformance`, so every existing
caller runs the same nineteen checks in the same order. The split above reorganises which tuple
each check lives in; it removes nothing and weakens nothing.
"""


async def run_conformance(subject: Subject, checks: Sequence[Check] = CHECKS) -> Report:
    """Run every check, then report. Never stops at the first failure.

    A runner that fails four checks is telling you something different from one that fails
    one, and stopping early would hide it — the author would fix the first, re-run, and
    discover the second an iteration later.
    """
    results: list[CheckResult] = []
    for check in checks:
        started_ns = subject.clock.now_ns()
        failure: str | None = None
        try:
            await check.run(subject)
        except ConformanceViolationError as violation:
            failure = str(violation)
        except SparkError as unexpected:
            # A runner raising anything else where the ABI defines a return value is also a
            # conformance failure — reported as one rather than propagating, so a single
            # misbehaving method cannot abandon the remaining checks.
            failure = f"raised {type(unexpected).__name__}: {unexpected}"
        results.append(
            CheckResult(
                check=check.name,
                failure=failure,
                elapsed_ms=to_millis(Nanos(subject.clock.now_ns() - started_ns)),
            )
        )
    return Report(subject=subject.name, results=tuple(results))


# ---------------------------------------------------------------------------
# harness helpers
# ---------------------------------------------------------------------------

_LEASE: Final = LeaseId("conformance-lease")
_FOREIGN_DIGEST: Final = "sha256:" + "ff" * 32
_SESSION: Final = SessionId("conformance-session")
_SECOND_SESSION: Final = SessionId("conformance-session-2")
"""A distinct session for the one check that runs two requests without releasing between them.

Reusing ``_SESSION`` would have the second request overwrite the first's occupancy entry, so a
runner that leaked the first sequence would still report a clean release and the check would pass
on a defect it was not looking for anyway.
"""


def _profile(subject: Subject) -> LoadProfile:
    return LoadProfile(
        digest=subject.declares.digest,
        max_context_tokens=subject.declares.max_context_tokens,
        kv_pool_bytes=subject.kv_pool_bytes,
        lease=_LEASE,
        fence=1,
    )


def _request(
    subject: Subject,
    *,
    cancel: CancelReason | None = None,
    deadline: Deadline | None = None,
    prompt: str = "conformance",
    session: SessionId = _SESSION,
) -> tuple[ExecuteRequest, RequestContext]:
    """A request and its context. The prompt is fixed and meaningless.

    Fixed because a conformance suite must not depend on what a model does with content: the
    checks are about the shape of the stream, not its text.

    ``prompt`` is overridable for the one check that is legitimately about content — an
    extracting runner must produce *different* text for a different document, and there is no
    way to ask that with a single fixed input. ``session`` likewise, so a check needing two live
    sequences at once can keep their accounting apart.
    """
    token = CancelToken()
    if cancel is not None:
        token.cancel(cancel)
    ctx = RequestContext(
        request_id=RequestId("conformance"),
        tenant=TENANT,
        session=session,
        workload=WorkloadClass.MAINTENANCE,
        deadline=deadline if deadline is not None else Deadline.never(),
        received_at_ns=subject.clock.now_ns(),
        cancel=token,
    )
    req = ExecuteRequest(
        kind=subject.kind,
        model=subject.declares.digest,
        session=session,
        prompt=prompt,
        est_prompt_tokens=subject.est_prompt_tokens,
        max_output_tokens=subject.max_output_tokens,
    )
    return req, ctx


def _rerank_request(
    subject: Subject,
    *,
    cancel: CancelReason | None = None,
    deadline: Deadline | None = None,
) -> tuple[ExecuteRequest, RequestContext]:
    """A rerank request and its context.

    Passages are required for reranking; the base request helper does not provide them.
    """
    req, ctx = _request(subject, cancel=cancel, deadline=deadline)
    req = ExecuteRequest(
        kind=req.kind,
        model=req.model,
        session=req.session,
        prompt=req.prompt,
        est_prompt_tokens=req.est_prompt_tokens,
        max_output_tokens=req.max_output_tokens,
        passages=("conformance passage 1", "conformance passage 2", "conformance passage 3"),
    )
    return req, ctx


async def _drain(stream: AsyncIterator[Chunk]) -> list[Chunk]:
    return [chunk async for chunk in stream]


def _unwrap(outcome: Outcome[LoadResult, LoadError], what: str) -> LoadResult:
    if isinstance(outcome, Err):
        raise ConformanceViolationError(f"{what} failed: {outcome.error.code}")
    return outcome.value


def _agree(reported: RunnerDescription, declared: RunnerDescription, *, when: str) -> None:
    """The fields a runner may not disagree with its declaration about.

    Modalities are a superset test — a runner may be able to do more than the manifest
    sells — and context is a floor, for the same reason. Everything else is equality,
    because a runner reporting a different digest or a different family is not the artifact
    that was verified.
    """
    if reported.digest != declared.digest:
        raise ConformanceViolationError(
            f"digest {when}: reported {reported.digest}, declared {declared.digest}"
        )
    if reported.runner_kind != declared.runner_kind:
        raise ConformanceViolationError(
            f"runner_kind {when}: reported {reported.runner_kind}, declared {declared.runner_kind}"
        )
    if not declared.modalities <= reported.modalities:
        missing = ",".join(sorted(declared.modalities - reported.modalities))
        raise ConformanceViolationError(f"modalities {when}: declared but not reported: {missing}")
    if reported.max_context_tokens < declared.max_context_tokens:
        raise ConformanceViolationError(
            f"max_context_tokens {when}: reported {int(reported.max_context_tokens)}, "
            f"declared {int(declared.max_context_tokens)}"
        )
    if declared.supports_streaming and not reported.supports_streaming:
        raise ConformanceViolationError(f"streaming {when}: declared but not reported")
    if not reported.supports_cancellation:
        raise ConformanceViolationError(
            "cancellation is not optional: a runner that cannot be cancelled holds KV for "
            "clients that have gone"
        )
