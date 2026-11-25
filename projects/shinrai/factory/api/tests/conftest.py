"""API tests run the pipeline against fakes, with no vision model listening.

`FACTORY_REQUIRE_VISION` makes a real job refuse to build without the model (`vision/vision_guard.py`).
These tests exercise the API around a job -- headers, readiness, records -- not the model, so the
guard is off here exactly as it is for the vision tests (`vision/tests/conftest.py`); a test that is
about the guard turns it back on itself.
"""
import pytest


@pytest.fixture(autouse=True)
def _vision_not_required_by_default(monkeypatch):
    monkeypatch.setenv("FACTORY_REQUIRE_VISION", "0")
