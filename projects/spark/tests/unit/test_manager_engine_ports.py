"""Engine port allocator — co-resident models must not all bind 8080."""

from __future__ import annotations

import pytest

from spark.common.errors import ConfigurationError
from spark.models.manager import ManagerPolicy, ModelManager


def test_manager_policy_rejects_invalid_engine_port_base() -> None:
    with pytest.raises(ConfigurationError, match="engine_port_base"):
        ManagerPolicy(engine_port_base=0)


def test_allocate_engine_port_is_monotonic() -> None:
    # Construct without wiring full deps — exercise the allocator via a minimal stub.
    class _Stub:
        pass

    mgr = object.__new__(ModelManager)
    mgr._policy = ManagerPolicy(engine_port_base=9000)  # type: ignore[attr-defined]
    mgr._next_engine_port = 9000  # type: ignore[attr-defined]
    assert mgr._allocate_engine_port() == 9000  # type: ignore[attr-defined]
    assert mgr._allocate_engine_port() == 9001  # type: ignore[attr-defined]
    assert mgr._next_engine_port == 9002  # type: ignore[attr-defined]
