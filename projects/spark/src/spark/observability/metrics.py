"""Metric sinks, the declared families, and the label guard.

The label guard is the substantive part. Metric series live for months and multiply by
every label value, so a tenant id or a request id in a label is two problems at once: a
cardinality explosion that eventually takes down the scrape target, and a durable
record of who used the system, on a server whose entire premise is that it keeps no
such record. Logs are the right place for an id; they are retained for hours.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, cast

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client import Counter as PromCounter
from prometheus_client import Gauge as PromGauge
from prometheus_client import Histogram as PromHistogram
from prometheus_client.metrics import MetricWrapperBase

from spark.common.errors import ProtocolViolationError
from spark.interfaces.metrics import Buckets, Counter, Gauge, Histogram, Labels, MetricName

METRIC_FAMILIES: Final = frozenset(
    {
        "health",
        "latency",
        "scheduler",
        "plugins",
        "memory",
        "privacy",
        # Declared now, populated in Phase 2. Declaring it early keeps the naming
        # convention stable across the phase that introduces the hard part.
        "gpu",
        # The engine *process* — state, restarts, handshake duration, IPC round trips.
        # Separate from `gpu` on purpose: one describes the device and the other describes
        # whether there is a process in front of it, and an incident needs to tell a dead
        # engine from a saturated one.
        "engine",
        # C1 global residency / resource-management counters (promotions, pressure eviction).
        "model",
    }
)

FORBIDDEN_LABELS: Final = frozenset(
    {
        "tenant",
        "request_id",
        "session",
        "lease",
        "model_digest",
        "user",
        "prompt",
        "path",
        "query",
    }
)

DEFAULT_LATENCY_BUCKETS: Final[Buckets] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    30.0,
    60.0,
)
"""Reaches 60 s deliberately. A prefill of a 100k-token prompt is tens of seconds, and
a histogram whose last bucket is 10 s reports every one of them identically."""

# --- GPU Metrics -------------------------------------------------------------

GPU_DEVICE_ALLOCATABLE_BYTES: Final = MetricName("spark_gpu_device_allocatable_bytes")
GPU_DEVICE_USED_BYTES: Final = MetricName("spark_gpu_device_used_bytes")
GPU_LEDGER_OUTSTANDING_BYTES: Final = MetricName("spark_gpu_ledger_outstanding_bytes")
GPU_LEDGER_DIVERGENCE_RATIO: Final = MetricName("spark_gpu_ledger_divergence_ratio")
GPU_KV_CAPACITY_BYTES: Final = MetricName("spark_gpu_kv_capacity_bytes")
GPU_KV_USED_BYTES: Final = MetricName("spark_gpu_kv_used_bytes")
GPU_BANDWIDTH_BYTES_PER_STEP: Final = MetricName("spark_gpu_bandwidth_bytes_per_step")
GPU_DECODE_STEP_SECONDS: Final = MetricName("spark_gpu_decode_step_seconds")
GPU_BATCH_WIDTH: Final = MetricName("spark_gpu_batch_width")
GPU_ALLOCATION_FAILURES_TOTAL: Final = MetricName("spark_gpu_allocation_failures_total")

GPU_DECODE_BUCKETS: Final[Buckets] = (
    0.001,
    0.005,
    0.010,
    0.025,
    0.050,
    0.100,
    0.250,
    0.500,
)
"""Decode steps are fast. A 100ms step is already degrading interactive feel."""

# --- O2 Load / residency observability (S3-M12) -----------------------------------------
#
# Arch Rev §3.6 O2: model load duration, weight bytes by digest, KV pool occupancy at load.
# Names are constructed via :func:`metric_name` at the emit site (``models.manager``); the
# suffixes below are the contract. Label with ``digest`` (residency already does) — never
# ``model_digest``, which is forbidden as a high-cardinality identity key.

O2_LOAD_SECONDS_SUFFIX: Final = "load_seconds"
O2_WEIGHT_BYTES_SUFFIX: Final = "weight_bytes"
O2_KV_OCCUPANCY_AT_LOAD_SUFFIX: Final = "kv_pool_occupancy_at_load_bytes"


def metric_name(family: str, suffix: str) -> MetricName:
    """``spark_{family}_{suffix}``, with the family checked against the declared set.

    Names are constructed rather than written out so that a typo becomes a new,
    undiscoverable series instead of a dashboard that silently shows nothing.
    """
    if family not in METRIC_FAMILIES:
        raise ProtocolViolationError(
            f"unknown metric family {family!r}; declared: {sorted(METRIC_FAMILIES)}"
        )
    return MetricName(f"spark_{family}_{suffix}")


def _check_labels(name: MetricName, labels: Labels) -> None:
    offenders = sorted(set(labels) & FORBIDDEN_LABELS)
    if offenders:
        raise ProtocolViolationError(
            f"metric {name} uses high-cardinality label(s) {offenders}; "
            "identity belongs in log records, not in metric series"
        )


class _NoOp:
    """One object satisfying all three instrument protocols."""

    def inc(self, amount: float = 1.0) -> None:
        del amount

    def dec(self, amount: float = 1.0) -> None:
        del amount

    def set(self, value: float) -> None:
        del value

    def observe(self, value: float) -> None:
        del value


_NO_OP: Final = _NoOp()


class NullMetricsSink:
    """For development and tests: validates labels, records nothing.

    Validating even when discarding is intentional — otherwise a forbidden label ships
    to production undetected because every local run used the null sink.
    """

    def counter(self, name: MetricName, labels: Labels) -> Counter:
        _check_labels(name, labels)
        return _NO_OP

    def gauge(self, name: MetricName, labels: Labels) -> Gauge:
        _check_labels(name, labels)
        return _NO_OP

    def histogram(self, name: MetricName, labels: Labels, buckets: Buckets) -> Histogram:
        del buckets
        _check_labels(name, labels)
        return _NO_OP

    def render(self) -> tuple[bytes, str]:
        """Empty Prometheus text so ``GET /metrics`` is never 501 when metrics are off.

        B2: the gateway duck-types ``render``; without this, ``metrics_enabled=false``
        returned ``Metrics rendering not supported by current sink`` and broke H200
        observability under ``SPARK_ENV=development``.
        """
        return b"# spark metrics disabled (NullMetricsSink)\n", "text/plain; version=0.0.4; charset=utf-8"


class PrometheusMetricsSink:
    """Pull-based. Instruments are created once and cached by name and label keys."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self._registry = registry if registry is not None else CollectorRegistry()
        self._metrics: dict[tuple[str, tuple[str, ...]], MetricWrapperBase] = {}

    @property
    def registry(self) -> CollectorRegistry:
        return self._registry

    def counter(self, name: MetricName, labels: Labels) -> Counter:
        family = self._family(
            name,
            labels,
            lambda keys: PromCounter(name, _documentation(name), keys, registry=self._registry),
        )
        return cast("Counter", _bind(family, labels))

    def gauge(self, name: MetricName, labels: Labels) -> Gauge:
        family = self._family(
            name,
            labels,
            lambda keys: PromGauge(name, _documentation(name), keys, registry=self._registry),
        )
        return cast("Gauge", _bind(family, labels))

    def histogram(self, name: MetricName, labels: Labels, buckets: Buckets) -> Histogram:
        family = self._family(
            name,
            labels,
            lambda keys: PromHistogram(
                name, _documentation(name), keys, registry=self._registry, buckets=buckets
            ),
        )
        return cast("Histogram", _bind(family, labels))

    def render(self) -> tuple[bytes, str]:
        """The scrape payload and its content type, for the ``/metrics`` route."""
        return generate_latest(self._registry), CONTENT_TYPE_LATEST

    def _family(
        self,
        name: MetricName,
        labels: Labels,
        create: Callable[[tuple[str, ...]], MetricWrapperBase],
    ) -> MetricWrapperBase:
        """Create the family once, then reuse it.

        Not an optimisation: ``prometheus_client`` raises on duplicate registration, so
        without this the second call site of any metric would fail at runtime.
        """
        _check_labels(name, labels)
        label_keys = tuple(sorted(labels))
        key = (name, label_keys)
        family = self._metrics.get(key)
        if family is None:
            family = create(label_keys)
            self._metrics[key] = family
        return family


def _documentation(name: MetricName) -> str:
    """prometheus_client requires a description; the name already carries the meaning,
    and a second English sentence would only drift from it."""
    return name.replace("_", " ")


def _bind(family: MetricWrapperBase, labels: Labels) -> object:
    """A labelled family is not itself an instrument — ``.labels()`` returns the child.

    Typed as ``object`` and narrowed by the caller's ``cast``: prometheus_client's own
    annotations do not distinguish the three instrument kinds at this point, so the
    narrowing has to happen where the kind is known.
    """
    return family.labels(**labels) if labels else family
