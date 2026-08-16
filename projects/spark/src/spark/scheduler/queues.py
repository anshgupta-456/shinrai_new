"""Bounded per-workload FIFO queues.

The queue is the only place in the system where requests wait, so it is the only
place that needs a depth limit. A queue that grows without limit converts a
capacity problem into a latency problem and then into an out-of-memory problem.
"""

from __future__ import annotations

from collections import deque

from spark.common.clock import Clock
from spark.common.context import WorkloadClass
from spark.common.ids import QueueId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Millis
from spark.interfaces.scheduler import (
    DispatchBudget,
    Priority,
    QueuePolicy,
    QueueTicket,
    Rejected,
    RejectReason,
    ScheduledRequest,
)
from spark.scheduler.prediction import predict_start_ms


class BoundedQueuePolicy:
    """Implements :class:`QueuePolicy`.

    One FIFO per ``WorkloadClass``. ``take`` drains priority-first (interactive
    before bulk before maintenance) up to the three-dimensional dispatch budget.
    """

    def __init__(self, depths: dict[WorkloadClass, int], clock: Clock) -> None:
        self._depths = depths
        self._clock = clock
        self._queues: dict[WorkloadClass, deque[ScheduledRequest]] = {
            wc: deque() for wc in WorkloadClass
        }
        self._avg_service_ms = Millis(100)

    async def offer(self, req: ScheduledRequest) -> Outcome[QueueTicket, Rejected]:
        wc = req.ctx.workload
        q = self._queues[wc]
        max_depth = self._depths.get(wc, 0)
        if len(q) >= max_depth:
            return Err(Rejected(reason=RejectReason.QUEUE_FULL, retry_after_ms=None))

        q.append(req)
        pos = len(q)

        depths_snapshot = {QueueId(k.value): len(v) for k, v in self._queues.items()}
        wait_ms = predict_start_ms(depths_snapshot, self._avg_service_ms)
        start_ms = Millis(self._clock.wall_ms() + int(wait_ms))

        return Ok(QueueTicket(queue=QueueId(wc.value), position=pos, predicted_start_ms=start_ms))

    async def take(self, budget: DispatchBudget) -> tuple[ScheduledRequest, ...]:
        taken: list[ScheduledRequest] = []
        req_count = 0
        prefill_tokens = 0
        total_cost = 0

        for priority in sorted(Priority):
            wcs = [wc for wc in WorkloadClass if Priority.of(wc) == priority]
            for wc in wcs:
                q = self._queues[wc]
                while q:
                    candidate = q[0]
                    if req_count >= budget.max_requests:
                        break
                    if prefill_tokens + int(candidate.est_prompt_tokens) > int(
                        budget.max_prefill_tokens
                    ):
                        break
                    if total_cost + int(candidate.cost) > int(budget.max_cost):
                        break

                    req = q.popleft()
                    taken.append(req)
                    req_count += 1
                    prefill_tokens += int(req.est_prompt_tokens)
                    total_cost += int(req.cost)

            if req_count >= budget.max_requests:
                break

        return tuple(taken)

    def depth(self, queue: QueueId) -> int:
        for wc, q in self._queues.items():
            if wc.value == str(queue):
                return len(q)
        return 0

    def depths(self) -> dict[str, int]:
        """All queue depths for status/metrics. Keys are workload class names."""
        return {wc.value: len(q) for wc, q in self._queues.items()}

    def total_depth(self) -> int:
        return sum(len(q) for q in self._queues.values())


_: type[QueuePolicy] = BoundedQueuePolicy  # structural conformance check
