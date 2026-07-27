"""The registry: every component's probe, run concurrently, bounded, rolled up.

Three properties matter more than the aggregation itself.

*Bounded.* Each probe is raced against a timeout enforced by the event loop. The
injected ``Clock`` cannot do this — only the loop can abandon an await — so this is the
one place in the runtime that reads real time for control flow rather than for
measurement. A component that wedges is reported as failing on schedule, which is the
entire purpose of liveness.

*Concurrent.* Probes are independent, and running them in sequence makes the endpoint's
latency the sum of the slowest paths. Under a per-second scrape that is how a health
check becomes the reason a process looks unhealthy.

*Fail-closed.* A probe that raises is reported failing rather than propagated. An
exception escaping to the caller produces a 500 with no component detail, at exactly
the moment the detail is needed.
"""

from __future__ import annotations

import asyncio
from types import MappingProxyType
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.errors import WiringError
from spark.common.ids import ComponentId
from spark.common.units import Millis
from spark.health import probes
from spark.interfaces.health import HealthProvider, Probe, ProbeKind, Status, SystemHealth
from spark.interfaces.metrics import MetricsSink
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "health.registry"
REGISTRY_ID: Final = ComponentId(COMPONENT)

STATUS_GAUGE: Final = metric_name("health", "status")
"""0 ok, 1 degraded, 2 failing — the same ranking the rollup uses, so a dashboard and
the endpoint cannot disagree."""

PROBE_SECONDS: Final = metric_name("health", "probe_seconds")
PROBE_FAILURES: Final = metric_name("health", "probe_failures_total")

_PROBE_BUCKETS: Final = (0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0)
"""Tight, because a probe that reaches the top bucket has already failed its contract."""


class HealthRegistry:
    """Holds providers and answers the three questions. Not itself a provider.

    Registration happens once, at composition. There is no dynamic registration at
    request time: a component that appears and disappears makes the health surface
    unreadable, and every subsystem's lifetime here is the process's lifetime.
    """

    def __init__(
        self,
        clock: Clock,
        metrics: MetricsSink,
        *,
        probe_timeout_ms: Millis,
        logger: Any | None = None,
    ) -> None:
        if probe_timeout_ms <= 0:
            raise WiringError("probe_timeout_ms must be positive; an unbounded probe cannot fail")
        self._clock = clock
        self._metrics = metrics
        self._timeout_ms = probe_timeout_ms
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._providers: dict[ComponentId, HealthProvider] = {}

    def register(self, provider: HealthProvider) -> None:
        component = provider.component_id
        if component in self._providers:
            # Two components answering under one name means one of them is invisible,
            # and which one is invisible depends on registration order.
            raise WiringError(f"component {component!r} is already registered for health")
        self._providers[component] = provider

    @property
    def components(self) -> tuple[ComponentId, ...]:
        return tuple(self._providers)

    async def check(self, kind: ProbeKind) -> SystemHealth:
        providers = tuple(self._providers.values())
        if not providers:
            return self._empty(kind)

        results = await asyncio.gather(*(self._probe(provider, kind) for provider in providers))
        components: dict[ComponentId, Probe] = dict(results)
        status = probes.worst(components.values())

        for component, probe in components.items():
            self._metrics.gauge(STATUS_GAUGE, {"kind": kind.value, "component": component}).set(
                probe.status.rank
            )

        return SystemHealth(
            kind=kind,
            status=status,
            components=MappingProxyType(components),
            checked_at_ns=self._clock.now_ns(),
        )

    async def _probe(self, provider: HealthProvider, kind: ProbeKind) -> tuple[ComponentId, Probe]:
        component = provider.component_id
        started = self._clock.now_ns()
        try:
            result = await asyncio.wait_for(provider.probe(kind), timeout=self._timeout_ms / 1000)
        except TimeoutError:
            result = probes.failing(
                self._clock, probes.PROBE_TIMEOUT, timeout_ms=int(self._timeout_ms)
            )
            self._log.warning(
                "health_probe_timeout",
                component=component,
                kind=kind.value,
                code=result.detail.code,
            )
        except asyncio.CancelledError:
            # Shutdown, not a component fault. Propagating keeps cancellation honest.
            raise
        except Exception:
            result = probes.failing(self._clock, probes.PROBE_RAISED)
            self._log.exception(
                "health_probe_raised", component=component, kind=kind.value, code=result.detail.code
            )
        finally:
            elapsed_s = (self._clock.now_ns() - started) / 1e9
            self._metrics.histogram(PROBE_SECONDS, {"kind": kind.value}, _PROBE_BUCKETS).observe(
                elapsed_s
            )

        if result.status is not Status.OK:
            self._metrics.counter(
                PROBE_FAILURES, {"kind": kind.value, "component": component}
            ).inc()
        return component, result

    def _empty(self, kind: ProbeKind) -> SystemHealth:
        """No providers is a wiring failure, reported as failing rather than as healthy.

        Answering OK here would let a runtime that wired up nothing pass its readiness
        gate and start taking traffic. The synthetic component keeps the response shape
        identical, so a caller needs no special case to read it.
        """
        probe = probes.failing(self._clock, probes.NO_PROVIDERS)
        self._log.error("health_no_providers", kind=kind.value, code=probe.detail.code)
        return SystemHealth(
            kind=kind,
            status=Status.FAILING,
            components=MappingProxyType({REGISTRY_ID: probe}),
            checked_at_ns=self._clock.now_ns(),
        )
