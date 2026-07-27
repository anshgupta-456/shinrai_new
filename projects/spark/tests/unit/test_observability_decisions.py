"""The decision log has to satisfy two audiences at once: a counter for the dashboard
and a record for the incident. These tests assert both, and that neither can carry a
tenant into a metric series."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

import pytest
import structlog

from spark.interfaces.scheduler import AdmissionOutcome, DecisionReason
from spark.observability.decisions import DECISIONS_TOTAL, StructlogDecisionLog
from spark.observability.logging import configure_logging, get_logger
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from tests.fixtures.builders import make_decision, make_scheduled_request


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        yield
    finally:
        root.handlers, root.level = saved_handlers, saved_level
        structlog.reset_defaults()


def test_the_counter_is_labelled_by_the_decisions_shape_not_its_subject() -> None:
    metrics = PrometheusMetricsSink()
    log = StructlogDecisionLog(metrics, logger=get_logger("test"))

    log.record(
        make_scheduled_request(),
        make_decision(outcome=AdmissionOutcome.REJECT, reason=DecisionReason.QUEUE_FULL),
    )

    text = metrics.render()[0].decode()
    assert DECISIONS_TOTAL == "spark_scheduler_decisions_total"
    assert 'outcome="reject"' in text
    assert 'reason="queue_full"' in text
    assert 'workload="interactive"' in text
    assert "tenant" not in text


def test_repeated_decisions_accumulate_per_reason() -> None:
    metrics = PrometheusMetricsSink()
    log = StructlogDecisionLog(metrics, logger=get_logger("test"))
    req = make_scheduled_request()

    for _ in range(3):
        log.record(req, make_decision(reason=DecisionReason.TENANT_THROTTLED))
    log.record(req, make_decision(reason=DecisionReason.CAPACITY_AVAILABLE))

    text = metrics.render()[0].decode()
    assert 'reason="tenant_throttled",workload="interactive"} 3.0' in text
    assert 'reason="capacity_available",workload="interactive"} 1.0' in text


def test_the_record_names_the_reason_and_what_was_true_at_the_time(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    log = StructlogDecisionLog(NullMetricsSink())

    log.record(
        make_scheduled_request(prompt_tokens=4096, cost=4096),
        make_decision(
            outcome=AdmissionOutcome.QUEUE,
            reason=DecisionReason.QUEUED_BEHIND_WORK,
            predicted_start_ms=1500,
        ),
    )

    (record,) = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    assert record["event"] == "admission_decision"
    assert record["outcome"] == "queue"
    assert record["reason"] == "queued_behind_work"
    assert record["predicted_start_ms"] == 1500
    assert record["tokens"] == 4096
    assert record["cost"] == 4096
    assert record["depth"] == 1
    assert record["inflight"] == 2
    assert record["queue"] == "interactive"


def test_the_record_carries_identity_because_a_log_is_where_identity_belongs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    log = StructlogDecisionLog(NullMetricsSink())

    log.record(make_scheduled_request(), make_decision())

    (record,) = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    assert record["model_alias"] == "chat-default"
    assert record["workload"] == "interactive"


def test_nothing_the_decision_log_writes_is_dropped_by_redaction(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # If a field name here were not allow-listed, the record would still be emitted and
    # the missing field would only show up when someone needed it during an incident.
    configure_logging(level="info", json_output=True)
    StructlogDecisionLog(NullMetricsSink()).record(make_scheduled_request(), make_decision())

    (record,) = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    assert "redacted" not in record


def test_a_rejected_decision_has_no_queue_or_prediction(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    StructlogDecisionLog(NullMetricsSink()).record(
        make_scheduled_request(),
        make_decision(
            outcome=AdmissionOutcome.REJECT,
            reason=DecisionReason.DEADLINE_UNREACHABLE,
            predicted_start_ms=None,
            queue=None,
        ),
    )

    (record,) = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    assert record["predicted_start_ms"] is None
    assert record["queue"] is None
    assert record["reason"] == "deadline_unreachable"
