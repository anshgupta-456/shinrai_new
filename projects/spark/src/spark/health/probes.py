"""Building a probe, and the codes the registry itself reports.

Facts are validated here rather than trusted. ``Fact`` says numbers and flags, but a
component author reaching for ``ProbeDetail(code="load_failed", facts={"path": ...})``
is a natural mistake, and health output is the most widely scraped surface the process
has — it goes to Prometheus, to an orchestrator, and into incident tickets. Catching a
string at construction keeps the type's promise real.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Final

from spark.common.clock import Clock
from spark.common.errors import ProtocolViolationError
from spark.interfaces.health import NO_FACTS, Fact, Probe, ProbeDetail, Status

PROBE_TIMEOUT: Final = "probe_timeout"
"""The component did not answer within the configured budget."""

PROBE_RAISED: Final = "probe_raised"
"""The component's probe raised. Reported as failing, never propagated to the caller."""

NO_PROVIDERS: Final = "no_providers"
"""Nothing is registered, which is a composition failure rather than a health answer."""

STARTING: Final = "starting"
NOT_READY: Final = "not_ready"
READY: Final = "ready"
RUNNING: Final = "running"
STOPPED: Final = "stopped"


def facts(**values: Fact) -> Mapping[str, Fact]:
    """Validate and freeze. Rejects anything that is not a number or a flag."""
    if not values:
        return NO_FACTS
    for key, value in values.items():
        # bool first: it is a subclass of int, and treating it as one loses the
        # distinction between "3 leases" and "leases: true" in the output.
        if not isinstance(value, (bool, int, float)):
            raise ProtocolViolationError(
                f"health fact {key!r} is {type(value).__name__}; "
                "facts are numbers and flags only, so that health output cannot carry content"
            )
    return MappingProxyType(dict(values))


def probe(status: Status, code: str, clock: Clock, **values: Fact) -> Probe:
    return Probe(
        status=status,
        detail=ProbeDetail(code=code, facts=facts(**values)),
        checked_at_ns=clock.now_ns(),
    )


def ok(clock: Clock, code: str = READY, **values: Fact) -> Probe:
    return probe(Status.OK, code, clock, **values)


def degraded(clock: Clock, code: str, **values: Fact) -> Probe:
    """Serving with reduced capability.

    Distinct from failing on purpose: a runtime with one of two models resident can
    still answer, and removing it from rotation would turn a partial outage into a
    total one.
    """
    return probe(Status.DEGRADED, code, clock, **values)


def failing(clock: Clock, code: str, **values: Fact) -> Probe:
    return probe(Status.FAILING, code, clock, **values)


def worst(probes: Iterable[Probe]) -> Status:
    """The rollup rule: one failing component makes the system failing.

    Deliberately not a majority or an average. Health is a question about whether the
    process can be trusted with traffic, and "most of it works" is not a yes.
    """
    ranked = sorted((p.status for p in probes), key=lambda s: s.rank, reverse=True)
    return ranked[0] if ranked else Status.FAILING
