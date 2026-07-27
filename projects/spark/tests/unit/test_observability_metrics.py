"""The label guard is the point of these tests. A cardinality mistake is not caught by
review — it is caught weeks later by a Prometheus instance that has stopped ingesting."""

from __future__ import annotations

import pytest

from spark.common.errors import ProtocolViolationError
from spark.interfaces.metrics import MetricName
from spark.observability.metrics import (
    DEFAULT_LATENCY_BUCKETS,
    FORBIDDEN_LABELS,
    NullMetricsSink,
    PrometheusMetricsSink,
    metric_name,
)


def test_a_name_is_built_from_a_declared_family() -> None:
    assert metric_name("scheduler", "decisions_total") == "spark_scheduler_decisions_total"


def test_an_undeclared_family_is_refused() -> None:
    with pytest.raises(ProtocolViolationError, match="unknown metric family"):
        metric_name("shceduler", "decisions_total")


@pytest.mark.parametrize("label", sorted(FORBIDDEN_LABELS))
def test_every_forbidden_label_is_refused_by_both_sinks(label: str) -> None:
    name = metric_name("scheduler", "decisions_total")

    for sink in (NullMetricsSink(), PrometheusMetricsSink()):
        with pytest.raises(ProtocolViolationError, match="high-cardinality"):
            sink.counter(name, {label: "value"})


def test_the_null_sink_validates_even_though_it_records_nothing() -> None:
    # Otherwise a forbidden label reaches production undetected, because every local
    # run and every test used the null sink.
    with pytest.raises(ProtocolViolationError):
        NullMetricsSink().histogram(
            metric_name("latency", "seconds"), {"tenant": "t"}, DEFAULT_LATENCY_BUCKETS
        )


def test_the_null_sink_accepts_allowed_labels_on_all_three_instruments() -> None:
    sink = NullMetricsSink()
    sink.counter(metric_name("plugins", "loads_total"), {"outcome": "ok"}).inc()
    sink.gauge(metric_name("memory", "reserved_bytes"), {"pool": "kv"}).set(1024)
    sink.histogram(
        metric_name("latency", "seconds"), {"route": "generate"}, DEFAULT_LATENCY_BUCKETS
    ).observe(0.5)


def test_a_counter_is_rendered_in_the_scrape_payload() -> None:
    sink = PrometheusMetricsSink()
    sink.counter(metric_name("scheduler", "decisions_total"), {"outcome": "admit"}).inc()

    payload, content_type = sink.render()
    text = payload.decode()

    assert "spark_scheduler_decisions_total" in text
    assert 'outcome="admit"' in text
    assert "text/plain" in content_type


def test_the_same_name_and_label_keys_reuse_one_instrument() -> None:
    # prometheus_client raises on duplicate registration, so caching is not an
    # optimisation here: without it the second call site of any metric crashes.
    sink = PrometheusMetricsSink()
    name = metric_name("scheduler", "decisions_total")

    sink.counter(name, {"outcome": "admit"}).inc()
    sink.counter(name, {"outcome": "reject"}).inc(3)

    text = sink.render()[0].decode()
    assert 'outcome="admit"} 1.0' in text
    assert 'outcome="reject"} 3.0' in text


def test_a_gauge_records_the_last_value_set() -> None:
    sink = PrometheusMetricsSink()
    gauge = sink.gauge(metric_name("memory", "reserved_bytes"), {"pool": "kv"})
    gauge.set(4096)
    gauge.set(2048)

    assert "spark_memory_reserved_bytes" in sink.render()[0].decode()
    assert 'pool="kv"} 2048.0' in sink.render()[0].decode()


def test_a_histogram_uses_the_buckets_it_was_given() -> None:
    sink = PrometheusMetricsSink()
    sink.histogram(metric_name("latency", "seconds"), {"route": "generate"}, (0.1, 1.0)).observe(
        0.5
    )

    text = sink.render()[0].decode()
    assert 'le="0.1"' in text
    assert 'le="1.0"' in text
    assert 'le="10.0"' not in text


def test_an_unlabelled_instrument_is_usable() -> None:
    sink = PrometheusMetricsSink()
    sink.counter(metric_name("privacy", "sweeps_total"), {}).inc()

    assert "spark_privacy_sweeps_total 1.0" in sink.render()[0].decode()


def test_sinks_are_isolated_so_tests_cannot_contaminate_each_other() -> None:
    first, second = PrometheusMetricsSink(), PrometheusMetricsSink()
    first.counter(metric_name("health", "probes_total"), {}).inc()

    assert "spark_health_probes_total" not in second.render()[0].decode()


def test_latency_buckets_reach_a_minute_because_prefill_can() -> None:
    assert max(DEFAULT_LATENCY_BUCKETS) >= 60.0
    assert sorted(DEFAULT_LATENCY_BUCKETS) == list(DEFAULT_LATENCY_BUCKETS)


def test_the_name_type_is_only_a_hint_not_a_bypass() -> None:
    # Nothing stops a caller constructing MetricName directly, so the label guard is
    # enforced at the sink rather than at name construction.
    with pytest.raises(ProtocolViolationError):
        PrometheusMetricsSink().counter(MetricName("spark_made_up_total"), {"request_id": "r"})
