"""Metrics: three instrument types and a sink that hands them out.

Narrow on purpose. A sink that also offered "log this event" or "record this sample
with arbitrary labels" would become the path by which unbounded label cardinality — a
tenant id, a request id, a filename — reaches the metrics backend, which is both a
privacy problem and the classic way to melt Prometheus.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NewType, Protocol

MetricName = NewType("MetricName", str)

type Labels = Mapping[str, str]
"""Label values must be low-cardinality and content-free.

Never a tenant id, request id, model digest, or anything derived from user input:
those belong in log records, which are retained briefly, not in metric series, which
are retained for months and multiply.
"""

type Buckets = tuple[float, ...]


class Counter(Protocol):
    def inc(self, amount: float = 1.0) -> None: ...


class Gauge(Protocol):
    def set(self, value: float) -> None: ...

    def inc(self, amount: float = 1.0) -> None: ...

    def dec(self, amount: float = 1.0) -> None: ...


class Histogram(Protocol):
    def observe(self, value: float) -> None: ...


class MetricsSink(Protocol):
    """Instruments are requested by name and cached by the implementation.

    Callers therefore need not hold references across a reload, and a component can
    ask for its instrument at the point of use without a construction-order dance.
    """

    def counter(self, name: MetricName, labels: Labels) -> Counter: ...

    def gauge(self, name: MetricName, labels: Labels) -> Gauge: ...

    def histogram(self, name: MetricName, labels: Labels, buckets: Buckets) -> Histogram: ...
