"""The fake clock's contract: time moves only when a test moves it."""

from __future__ import annotations

import asyncio

from spark.common.clock import FakeClock, SystemClock
from spark.common.units import Millis, Nanos


def test_fake_clock_does_not_advance_on_its_own() -> None:
    clock = FakeClock(start_ns=Nanos(1_000))
    assert clock.now_ns() == 1_000
    assert clock.now_ns() == 1_000


def test_advance_moves_monotonic_and_wall_together() -> None:
    clock = FakeClock(start_ns=Nanos(0), start_wall_ms=1_000)
    clock.advance(Millis(250))
    assert clock.now_ns() == 250_000_000
    assert clock.wall_ms() == 1_250


async def test_sleep_returns_only_once_time_has_passed() -> None:
    clock = FakeClock()
    task = asyncio.create_task(clock.sleep(Millis(100)))
    await asyncio.sleep(0)
    assert clock.sleepers == 1
    assert not task.done()

    clock.advance(Millis(99))
    await asyncio.sleep(0)
    assert not task.done(), "woke a sleeper one millisecond early"

    clock.advance(Millis(1))
    await task
    assert clock.sleepers == 0


async def test_a_zero_duration_sleep_does_not_park() -> None:
    clock = FakeClock()
    await clock.sleep(Millis(0))
    assert clock.sleepers == 0


async def test_advance_releases_only_the_sleepers_that_are_due() -> None:
    clock = FakeClock()
    short = asyncio.create_task(clock.sleep(Millis(10)))
    long = asyncio.create_task(clock.sleep(Millis(1_000)))
    await asyncio.sleep(0)

    clock.advance(Millis(10))
    await short
    assert not long.done()
    assert clock.sleepers == 1

    clock.advance(Millis(990))
    await long


def test_system_clock_monotonic_reading_never_goes_backwards() -> None:
    clock = SystemClock()
    readings = [clock.now_ns() for _ in range(100)]
    assert readings == sorted(readings)


def test_system_clock_separates_wall_from_monotonic() -> None:
    """Wall time is an epoch instant; the monotonic reading is not comparable to it."""
    clock = SystemClock()
    assert clock.wall_ms() > 1_700_000_000_000
