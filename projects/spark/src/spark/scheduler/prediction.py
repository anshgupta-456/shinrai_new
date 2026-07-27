"""Predicted wait time from queue state.

A pure function. The only thing scheduling promises a queued caller is an honest
estimate, so the estimate is a module rather than an incidental helper inside the
admission controller — it can be tested in isolation and improved without touching
any decision logic.
"""

from __future__ import annotations

from spark.common.ids import QueueId
from spark.common.units import Millis


def predict_start_ms(queue_depths: dict[QueueId, int], avg_service_ms: Millis) -> Millis:
    """Total queued work x average per-request service time.

    Honest rather than clever: the only alternative that does not require latency
    histograms is the one that says 'I do not know', and zero is less useful than a
    linear approximation.
    """
    total_queued = sum(queue_depths.values())
    return Millis(total_queued * int(avg_service_ms))
