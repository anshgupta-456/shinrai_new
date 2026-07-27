"""Fixtures shared by the whole suite.

The autouse fixture here is the important one: it strips ``SPARK_*`` from the
environment for every test. Without it, a developer who exported ``SPARK_ENV`` to run
the server locally would get different test results than CI, and the discrepancy would
be attributed to anything except the shell.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_ROOT / "config"


@pytest.fixture(autouse=True)
def _hermetic_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith("SPARK_"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def config_dir() -> Path:
    """The real shipped configuration, so the tests exercise what deploys."""
    return CONFIG_DIR
