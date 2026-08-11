"""The scheduler loop: the single dispatch loop that takes from queues and sends to runners.

One tick per interval: take requests up to the dispatch budget, resolve each to a
runner, start execution, and deliver the resulting stream to the completion registry.
The route handler awaits the Future and streams chunks to the client.

Memory release and session release are wrapped around the stream via ``_wrap_stream``,
so cleanup happens when the stream is exhausted or cancelled — never inside the loop.
"""

from __future__ import annotations

import asyncio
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


async def _wrap_stream(
    stream: AsyncIterator[ExecutionResult],
    runner: ModelRunner,
    req: ScheduledRequest,
    memory: MemoryBudgetManager,
    clock: Clock,
    metrics: MetricsSink,
    *,
    inflight: InflightTracker | None = None,
    digest: ModelDigest | None = None,
    completions: CompletionRegistry | None = None,
    alias: str | None = None,
) -> AsyncIterator[ExecutionResult]:
    """Yield chunks from the runner, then clean up runner session and memory.

    Cleanup happens in ``finally`` so it runs on normal exhaustion, on an exception,
    and on generator close (client disconnect). Inflight leave pairs with enter at
    dispatch so warm/cold eviction sees real traffic. Sequence-slot release pairs with
    ``begin_sequence`` so ``max_concurrent_sequences`` tracks live work, not registration.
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
        if completions is not None and alias is not None:
            completions.end_sequence(alias)
        if inflight is not None and digest is not None:
            inflight.leave(digest)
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
                try:
                    raw_stream = dispatcher.dispatch(handle.runner, req.payload, req.ctx)
                    stream = _wrap_stream(
                        raw_stream,
                        handle.runner,
                        req,
                        self._memory,
                        self._clock,
                        self._metrics,
                        inflight=self._inflight,
                        digest=digest,
                        completions=self._completions,
                        alias=alias,
                    )
                    self._completions.complete(req.ctx.request_id, stream)
                except Exception:
                    self._completions.end_sequence(alias)
                    if self._inflight is not None:
                        self._inflight.leave(digest)
                    raise
            except Exception as exc:
                self._completions.fail(req.ctx.request_id, exc)


_: type[Component] = SchedulerLoop  # structural conformance check
