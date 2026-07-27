"""Time as an injected dependency.

Two separate readings, deliberately not interchangeable:

``now_ns`` is **monotonic** and is the only thing deadlines and durations are ever
measured against. Wall-clock time steps backwards across an NTP correction, which
would silently expire every live lease.

``wall_ms`` is Unix epoch milliseconds and is used only where an absolute instant is
genuinely meant: the timestamp inside a ULID, and log records.

``FakeClock`` exists so that scheduler, lease and TTL behaviour is tested by advancing
time rather than by sleeping. A test suite that sleeps is a test suite that is either
slow or flaky, usually both.
"""

from __future__ import annotations

import asyncio
import time
from typing import Protocol

from spark.common.units import Millis, Nanos, to_nanos


class Clock(Protocol):
    def now_ns(self) -> Nanos:
        """Monotonic. Only valid for comparing against other readings of itself."""

    def wall_ms(self) -> int:
        """Unix epoch milliseconds. Never used for deadlines."""

    async def sleep(self, duration: Millis) -> None: ...


class SystemClock:
    """The production clock."""

    def now_ns(self) -> Nanos:
        return Nanos(time.monotonic_ns())

    def wall_ms(self) -> int:
        return time.time_ns() // 1_000_000

    async def sleep(self, duration: Millis) -> None:
        await asyncio.sleep(duration / 1000)


class FakeClock:
    """A clock that only moves when a test moves it.

    ``sleep`` registers a waiter and returns only once ``advance`` has passed its wake
    time, so code under test can await a real coroutine while the suite stays
    deterministic and instant.
    """

    def __init__(self, *, start_ns: Nanos = Nanos(0), start_wall_ms: int = 0) -> None:
        self._now = start_ns
        self._wall = start_wall_ms
        self._waiters: list[tuple[Nanos, asyncio.Event]] = []

    def now_ns(self) -> Nanos:
        return self._now

    def wall_ms(self) -> int:
        return self._wall

    async def sleep(self, duration: Millis) -> None:
        if duration <= 0:
            return
        wake_at = Nanos(self._now + to_nanos(duration))
        event = asyncio.Event()
        self._waiters.append((wake_at, event))
        await event.wait()

    def advance(self, duration: Millis) -> None:
        """Move time forward and release every waiter whose wake time has passed."""
        self._now = Nanos(self._now + to_nanos(duration))
        self._wall += duration
        still_waiting: list[tuple[Nanos, asyncio.Event]] = []
        for wake_at, event in self._waiters:
            if wake_at <= self._now:
                event.set()
            else:
                still_waiting.append((wake_at, event))
        self._waiters = still_waiting

    @property
    def sleepers(self) -> int:
        """How many coroutines are parked in ``sleep``. Useful for asserting quiescence."""
        return len(self._waiters)
