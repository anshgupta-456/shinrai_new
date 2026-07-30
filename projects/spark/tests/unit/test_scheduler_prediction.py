from __future__ import annotations

from spark.common.ids import QueueId
from spark.common.units import Millis
from spark.scheduler.prediction import predict_start_ms


def test_predict_empty_queue() -> None:
    assert predict_start_ms({}, Millis(100)) == Millis(0)
    assert predict_start_ms({QueueId("interact"): 0}, Millis(100)) == Millis(0)


def test_predict_linear_scaling() -> None:
    assert predict_start_ms({QueueId("q1"): 5}, Millis(100)) == Millis(500)
    assert predict_start_ms({QueueId("q1"): 2, QueueId("q2"): 3}, Millis(50)) == Millis(250)
