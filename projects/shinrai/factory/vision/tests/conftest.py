"""Tests run the pipeline against fakes, with no vision model listening.

`FACTORY_REQUIRE_VISION` makes a real job refuse to build without the model (`vision_guard.py`); the
tests that exercise the pipeline itself switch that off, and the one that tests the guard turns it back on.
"""
import pytest


@pytest.fixture(autouse=True)
def _vision_not_required_by_default(monkeypatch):
    monkeypatch.setenv("FACTORY_REQUIRE_VISION", "0")


@pytest.fixture(autouse=True)
def _an_event_loop_stays_current():
    """`asyncio.run` leaves no current loop behind, and older tests ask for one with `get_event_loop()`."""
    import asyncio

    yield
    try:
        asyncio.get_event_loop_policy().get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
