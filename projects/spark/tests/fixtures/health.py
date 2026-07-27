"""Health providers that misbehave on demand.

The registry's job is to survive badly-behaved components, so the fixtures are the
badly-behaved components: one that hangs, one that raises, one that answers differently
per probe kind.
"""

from __future__ import annotations

import asyncio

from spark.common.clock import Clock, FakeClock
from spark.common.ids import ComponentId
from spark.health import probes
from spark.interfaces.health import Probe, ProbeKind, Status


class FakeProvider:
    """Answers with a configured status, optionally slowly, optionally by raising."""

    def __init__(
        self,
        component: str,
        *,
        status: Status = Status.OK,
        per_kind: dict[ProbeKind, Status] | None = None,
        delay_s: float = 0.0,
        raises: BaseException | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._component = ComponentId(component)
        self._status = status
        self._per_kind = per_kind or {}
        self._delay_s = delay_s
        self._raises = raises
        self._clock = clock if clock is not None else FakeClock()
        self.calls: list[ProbeKind] = []

    @property
    def component_id(self) -> ComponentId:
        return self._component

    async def probe(self, kind: ProbeKind) -> Probe:
        self.calls.append(kind)
        if self._delay_s:
            await asyncio.sleep(self._delay_s)
        if self._raises is not None:
            raise self._raises
        status = self._per_kind.get(kind, self._status)
        return probes.probe(status, f"fake_{status.value}", self._clock, calls=len(self.calls))
