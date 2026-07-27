"""``ZeroPersistenceAuditor``: the control that keeps holding after boot.

A startup assertion proves the host was compliant at 03:00. It says nothing about
03:20, and a mount can appear under a running process — that is a single ``docker
exec`` or a systemd unit away, and it leaves no trace in this process at all. So the
audit is re-run on every readiness probe, and a host that stops being compliant takes
this instance out of rotation instead of quietly writing somebody's KV cache to a disk.

The re-audit is throttled by the injected clock. Readiness is scraped, sometimes once a
second by several probes at once, and while reading two pseudo-files is cheap it is not
free — the throttle keeps a monitoring system from becoming the load.
"""

from __future__ import annotations

from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.errors import HostInvariantError
from spark.common.ids import ComponentId
from spark.common.units import Millis, Nanos, to_nanos
from spark.health import probes
from spark.hostguard.assertions import (
    ALL_CODES,
    PERSISTENT_WRITE_CODES,
    HostPolicy,
    Violation,
    audit,
)
from spark.hostguard.host import HostInspector
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.metrics import MetricsSink
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "hostguard.auditor"
AUDITOR_ID: Final = ComponentId(COMPONENT)

VIOLATIONS_GAUGE: Final = metric_name("privacy", "host_violations")
"""Labelled by code, and expected to be zero for every code, in every environment where
the corresponding control is required."""

WRITABLE_PERSISTENT_GAUGE: Final = metric_name("privacy", "writable_persistent_mounts")
"""The one number an operator can alert on directly. Must stay 0.

Deliberately named for what is measurable. A ``disk_writes_outside_tmpfs_total`` counter
would need kernel tracing to be true, and a metric that cannot be honest is worse than
one that is narrow."""

AUDITS_TOTAL: Final = metric_name("privacy", "audits_total")

NOT_AUDITED: Final = "not_audited"
COMPLIANT: Final = "compliant"
VIOLATIONS_PRESENT: Final = "violations_present"


class ZeroPersistenceAuditor:
    """A ``Component`` and a ``HealthProvider``. Asserts at start; re-checks on readiness."""

    def __init__(
        self,
        host: HostInspector,
        policy: HostPolicy,
        clock: Clock,
        metrics: MetricsSink,
        *,
        min_interval_ms: Millis = Millis(1_000),
        logger: Any | None = None,
    ) -> None:
        self._host = host
        self._policy = policy
        self._clock = clock
        self._metrics = metrics
        self._min_interval_ns = to_nanos(min_interval_ms)
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._violations: tuple[Violation, ...] | None = None
        self._checked_at_ns: Nanos | None = None

    @property
    def component_id(self) -> ComponentId:
        return AUDITOR_ID

    @property
    def violations(self) -> tuple[Violation, ...] | None:
        """The most recent result, or ``None`` before the first audit."""
        return self._violations

    async def start(self) -> None:
        """Fail closed. A non-compliant host produces a process that never served.

        Duplicating ``bootstrap``'s own ``assert_host_invariants`` call is deliberate:
        that one runs before anything is constructed, and this one makes the component
        self-sufficient rather than dependent on its caller having remembered.
        """
        violations = self._run()
        if violations:
            raise HostInvariantError(
                "host invariants violated at start: " + ", ".join(str(v) for v in violations)
            )
        self._log.info("hostguard_verified", component=COMPONENT, phase="start")

    async def stop(self, deadline: Deadline) -> None:
        """Nothing to release. The auditor holds no resource by design."""
        del deadline

    async def probe(self, kind: ProbeKind) -> Probe:
        if kind is ProbeKind.LIVENESS:
            # A mount appearing is not a reason to kill the process; it is a reason to
            # stop sending it work. Conflating the two turns a fixable misconfiguration
            # into a restart loop.
            return probes.ok(self._clock, probes.RUNNING)

        if kind is ProbeKind.STARTUP:
            if self._violations is None:
                return probes.failing(self._clock, NOT_AUDITED)
            return self._verdict(self._violations)

        return self._verdict(self._audit_throttled())

    def _verdict(self, violations: tuple[Violation, ...]) -> Probe:
        if violations:
            return probes.failing(
                self._clock,
                VIOLATIONS_PRESENT,
                violations=len(violations),
                writable_persistent=_writable_persistent(violations),
            )
        return probes.ok(self._clock, COMPLIANT, violations=0)

    def _audit_throttled(self) -> tuple[Violation, ...]:
        now = self._clock.now_ns()
        fresh = (
            self._violations is not None
            and self._checked_at_ns is not None
            and now - self._checked_at_ns < self._min_interval_ns
        )
        if fresh and self._violations is not None:
            return self._violations
        return self._run()

    def _run(self) -> tuple[Violation, ...]:
        violations = audit(self._host, self._policy)
        self._violations = violations
        self._checked_at_ns = self._clock.now_ns()

        self._metrics.counter(
            AUDITS_TOTAL, {"outcome": VIOLATIONS_PRESENT if violations else COMPLIANT}
        ).inc()
        self._metrics.gauge(WRITABLE_PERSISTENT_GAUGE, {}).set(_writable_persistent(violations))
        # Zero is published for every code, not only the ones that fired, so an alert on
        # "no data" is distinguishable from an alert on "zero violations".
        counts = dict.fromkeys(ALL_CODES, 0)
        for violation in violations:
            counts[violation.code] = counts.get(violation.code, 0) + 1
        for code, count in counts.items():
            self._metrics.gauge(VIOLATIONS_GAUGE, {"code": code}).set(count)

        for violation in violations:
            self._log.error(
                "hostguard_violation",
                component=COMPONENT,
                code=violation.code,
                path=str(violation.path) if violation.path is not None else None,
                kind=violation.fstype,
            )
        return violations


def _writable_persistent(violations: tuple[Violation, ...]) -> int:
    return sum(1 for v in violations if v.code in PERSISTENT_WRITE_CODES)
