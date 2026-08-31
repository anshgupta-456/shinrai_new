"""The scheduler loop: the single dispatch loop that takes from queues and sends to runners.

One tick per interval: take requests up to the dispatch budget, resolve each to a
runner, start execution, and deliver the resulting stream to the completion registry.
The route handler awaits the Future and streams chunks to the client.

Memory release and session release are wrapped around the stream via ``_wrap_stream``,
so cleanup happens when the stream is exhausted or cancelled — never inside the loop.
"""

from __future__ import annotations

import asyncio
import weakref
from collections import deque
from collections.abc import AsyncIterator

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.errors import RequestCancelledError
from spark.common.ids import ComponentId, ModelDigest
from spark.common.result import Err
from spark.common.units import Millis
from spark.interfaces.lifecycle import Component
from spark.interfaces.memory import MemoryBudgetManager
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.runner import ModelRunner
from spark.interfaces.scheduler import DispatchBudget, QueuePolicy, Router, ScheduledRequest
from spark.models.residency import InflightTracker
from spark.observability.logging import get_logger
from spark.observability.metrics import DEFAULT_LATENCY_BUCKETS, metric_name
from spark.scheduler.dispatch import CompletionRegistry
from spark.scheduler.dispatch_registry import DispatchRegistry, ExecutionResult

_log = get_logger("scheduler.loop")

TTFT_SECONDS = metric_name("latency", "ttft_seconds")
ITL_SECONDS = metric_name("latency", "itl_seconds")


class _DispatchRelease:
    """Everything one dispatch acquired, released exactly once.

    Acquire happens in ``_tick`` before the runner is touched, because
    ``max_concurrent_sequences`` has to count a dispatch the moment it is committed —
    otherwise the next tick dispatches again against a stale count. Release therefore
    cannot live only in the stream's ``finally``: that ``finally`` belongs to an async
    generator and does not run unless something iterated it.

    Nothing does, if the consumer goes away first. ``_tick`` builds the generator and
    hands it to ``complete()``; the route only reaches its first ``__anext__`` an event
    loop tick later. A client that disconnects inside that window leaves the generator
    un-started, and ``aclose()`` on an un-started generator does not enter the body. The
    slot and the inflight count then stay held for the life of the process, and on an
    alias with ``max_concurrent_sequences=1`` that alias never dispatches again —
    ``_tick``'s ``_deferred`` list has no expiry, so every later request cycles forever.

    So the release is an object with one owner and several possible callers, idempotent
    by construction, and ``_tick`` fires it directly whenever it can prove no consumer
    will.
    """

    __slots__ = (
        "_alias",
        "_completions",
        "_digest",
        "_done",
        "_inflight",
        "_lease",
        "_memory",
        "_runner",
        "_session",
    )

    def __init__(
        self,
        *,
        completions: CompletionRegistry,
        alias: str,
        inflight: InflightTracker | None,
        digest: ModelDigest | None,
        runner: ModelRunner,
        req: ScheduledRequest,
        memory: MemoryBudgetManager,
    ) -> None:
        self._completions = completions
        self._alias = alias
        self._inflight = inflight
        self._digest = digest
        self._runner = runner
        self._memory = memory
        self._session = req.payload.session
        self._lease = req.lease
        self._done = False

    def _release_counts(self) -> bool:
        """Give back the slot and the inflight count. ``False`` if already released."""
        if self._done:
            return False
        self._done = True
        self._completions.end_sequence(self._alias)
        if self._inflight is not None and self._digest is not None:
            self._inflight.leave(self._digest)
        return True

    async def __call__(self) -> None:
        if not self._release_counts():
            return
        if self._session is not None:
            await self._runner.release(self._session)
        if self._lease is not None:
            await self._memory.release(self._lease, zeroize=True)

    def abandoned(self) -> None:
        """Last-resort sync reclaim, from a finaliser on a collected un-started stream.

        A finaliser cannot await, so only the counts come back here — enough to keep the
        alias dispatching, which is the failure that stops the box. The runner session and
        the memory lease are said out loud rather than silently dropped: this path should
        be unreachable now that ``_tick`` releases on a refused ``complete()``, and a log
        line is how anyone would learn it is not.
        """
        if not self._release_counts():
            return
        _log.warning(
            "dispatch_stream_abandoned",
            alias=self._alias,
            has_session=self._session is not None,
            has_lease=self._lease is not None,
        )


async def _wrap_stream(
    stream: AsyncIterator[ExecutionResult],
    runner: ModelRunner,
    req: ScheduledRequest,
    memory: MemoryBudgetManager,
    clock: Clock,
    metrics: MetricsSink,
    *,
    release: _DispatchRelease | None = None,
) -> AsyncIterator[ExecutionResult]:
    """Yield chunks from the runner, then release everything the dispatch acquired.

    Cleanup happens in ``finally`` so it runs on normal exhaustion, on an exception,
    and on generator close after iteration started.

    It does **not** run when nothing ever iterated this generator — an async generator's
    body is not entered until the first ``__anext__``, and ``aclose()`` on an un-started
    one is a no-op. That case is real (a client that goes away between ``complete()`` and
    the first pull), so the release is an idempotent object the dispatcher can also fire
    itself rather than four statements only reachable from here.
    """
    try:
        first_token = True
        last_chunk_ns = clock.now_ns()

        async for chunk in stream:
            now_ns = clock.now_ns()
            if first_token:
                metrics.histogram(TTFT_SECONDS, {}, DEFAULT_LATENCY_BUCKETS).observe(
                    (now_ns - last_chunk_ns) / 1e9
                )
                first_token = False
            else:
                metrics.histogram(ITL_SECONDS, {}, DEFAULT_LATENCY_BUCKETS).observe(
                    (now_ns - last_chunk_ns) / 1e9
                )
            last_chunk_ns = now_ns

            yield chunk
    finally:
        if release is not None:
            await release()
        else:
            if req.payload.session is not None:
                await runner.release(req.payload.session)
            if req.lease is not None:
                await memory.release(req.lease, zeroize=True)


class SchedulerLoop:
    """Implements :class:`Component`.

    Spawns a background task that ticks every ``tick_interval_ms``. Each tick drains
    the queue up to the dispatch budget, resolves each request to a runner, starts
    execution, and delivers the stream to the completion registry.
    """

    def __init__(  # noqa: PLR0913 — a composition root's constructor names its collaborators
        self,
        *,
        queues: QueuePolicy,
        router: Router,
        memory: MemoryBudgetManager,
        completions: CompletionRegistry,
        clock: Clock,
        metrics: MetricsSink,
        tick_interval_ms: Millis,
        budget: DispatchBudget,
        dispatchers: DispatchRegistry,
        inflight: InflightTracker | None = None,
    ) -> None:
        self._queues = queues
        self._router = router
        self._memory = memory
        self._completions = completions
        self._clock = clock
        self._metrics = metrics
        self._tick_interval_ms = tick_interval_ms
        self._budget = budget
        self._dispatchers = dispatchers
        self._inflight = inflight
        self._id = ComponentId("scheduler.loop")
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._deferred: deque[ScheduledRequest] = deque()

    @property
    def component_id(self) -> ComponentId:
        return self._id

    @property
    def running(self) -> bool:
        return self._running

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._run())
        _log.info("scheduler_loop_started", tick_ms=int(self._tick_interval_ms))

    async def stop(self, deadline: Deadline) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                remaining = deadline.remaining(self._clock)
                await asyncio.wait_for(self._task, timeout=max(0.0, int(remaining) / 1000.0))
            except (TimeoutError, asyncio.CancelledError):
                pass
            self._task = None
        _log.info("scheduler_loop_stopped")

    async def _run(self) -> None:
        while self._running:
            try:
                await self._clock.sleep(self._tick_interval_ms)
                await self._tick()
            except asyncio.CancelledError:
                break
            except Exception:
                _log.exception("scheduler_tick_failed")

    async def _tick(self) -> None:
        reqs = await self._queues.take(self._budget)

        all_reqs = list(self._deferred) + list(reqs)
        self._deferred.clear()

        for req in all_reqs:
            if req.ctx.cancel.cancelled:
                self._completions.fail(
                    req.ctx.request_id, RequestCancelledError("request cancelled")
                )
                continue

            handle_outcome = await self._router.resolve(req.alias, req.needs)
            if isinstance(handle_outcome, Err):
                self._completions.fail(
                    req.ctx.request_id,
                    RuntimeError(f"routing failed: {handle_outcome.error.failure.value}"),
                )
                continue

            handle = handle_outcome.value

            active = self._completions.active_sequences(str(req.alias))
            if active >= handle.max_concurrent_sequences:
                self._deferred.append(req)
                continue

            try:
                # A lookup, never a branch. The loop does not know which kinds exist, and a
                # future ExecuteKind becomes reachable by registering a dispatcher rather than
                # by editing this line.
                dispatcher = self._dispatchers.resolve(req.payload.kind)
                digest = handle.digest
                alias = str(req.alias)
                self._completions.begin_sequence(alias)
                if self._inflight is not None:
                    self._inflight.enter(digest)
                release = _DispatchRelease(
                    completions=self._completions,
                    alias=alias,
                    inflight=self._inflight,
                    digest=digest,
                    runner=handle.runner,
                    req=req,
                    memory=self._memory,
                )
                try:
                    raw_stream = dispatcher.dispatch(handle.runner, req.payload, req.ctx)
                    stream = _wrap_stream(
                        raw_stream,
                        handle.runner,
                        req,
                        self._memory,
                        self._clock,
                        self._metrics,
                        release=release,
                    )
                except Exception:
                    await release()
                    raise
                # Backstop first, so the finaliser is armed before anything can drop the
                # stream. It holds no reference to `stream`, so arming it cannot be what
                # keeps `stream` alive.
                weakref.finalize(stream, release.abandoned)
                if not self._completions.complete(req.ctx.request_id, stream):
                    # Nobody is waiting: the route was cancelled while this was dispatching.
                    # Nothing will ever iterate this stream, so its `finally` will never
                    # run — release here or the slot is held for the life of the process.
                    await stream.aclose()
                    await release()
            except Exception as exc:
                self._completions.fail(req.ctx.request_id, exc)


_: type[Component] = SchedulerLoop  # structural conformance check
