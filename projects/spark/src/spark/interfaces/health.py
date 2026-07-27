"""Health: three probe kinds, structured details, no free text.

The three kinds are not synonyms and the distinction is load-bearing:

*startup* answers "did initialisation finish", and an orchestrator must not restart a
container for failing it while it is still legitimately starting.

*liveness* answers "is this process still functioning". Failing it means kill me.

*readiness* answers "can I serve traffic right now". A runner with zero free KV blocks
is alive and not ready, and conflating the two either kills a healthy process or keeps
routing traffic to one that cannot answer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Final, Protocol

from spark.common.ids import ComponentId


class ProbeKind(StrEnum):
    STARTUP = "startup"
    LIVENESS = "liveness"
    READINESS = "readiness"


class Status(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    """Serving, with reduced capability. Not a reason to remove from rotation."""
    FAILING = "failing"

    @property
    def rank(self) -> int:
        """Ordering for the worst-of rollup."""
        return _STATUS_RANK[self]


_STATUS_RANK: Final = {Status.OK: 0, Status.DEGRADED: 1, Status.FAILING: 2}

type Fact = int | float | bool
"""Detail values are numbers and flags only.

A ``str`` here would eventually hold a filename or an error message containing a
prompt, and health output is the most widely-scraped surface the process exposes.
"""

NO_FACTS: Final[Mapping[str, Fact]] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class ProbeDetail:
    """Structured. Never free text."""

    code: str
    facts: Mapping[str, Fact] = field(default=NO_FACTS)


@dataclass(frozen=True, slots=True)
class Probe:
    status: Status
    detail: ProbeDetail
    checked_at_ns: int


@dataclass(frozen=True, slots=True)
class SystemHealth:
    """The rollup. Worst status wins, and the components are named so it is actionable."""

    kind: ProbeKind
    status: Status
    components: Mapping[ComponentId, Probe]
    checked_at_ns: int


class HealthProvider(Protocol):
    """Implemented by every component that can be wrong in a way worth reporting."""

    @property
    def component_id(self) -> ComponentId: ...

    async def probe(self, kind: ProbeKind) -> Probe:
        """Must be cheap and must not block.

        A probe that performs real work turns a monitoring system into a load
        generator, and a probe that can hang makes liveness itself unreliable.
        """
