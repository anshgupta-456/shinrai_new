"""How the engine decides its pool sizes, and what it refuses.

Not marked ``gpu``: none of this needs a device. The resolution runs before any allocation, on
a number the probe hands over, which is exactly why it is testable here.

**Why this exists.** The engine is the budget authority, and it used to derive its pools by
multiplying whatever the probe measured by two hardcoded fractions. That silently contradicted
the doctrine stated in ``config/base.toml`` — *"Every number is stated rather than derived — a
budget computed from a 'total memory' probe changes when the host does, without review"* — and
it was caught in practice: on the H200 the fractions produced ``reserve=8.1 GB`` /
``kv_pool=80.5 GB`` while the operator-facing override block for that same machine documented
6 GB / 90 GB. Two plausible budgets, and the one in force was the one nobody wrote down.
"""

from __future__ import annotations

import pytest
from spark_engine.bootstrap import (
    KV_POOL_BYTES_ENV,
    RESERVE_BYTES_ENV,
    _stated_pools,
)

H200_ALLOCATABLE = 150_101_557_248
"""143148 MiB, as measured on hcd-dept-h200. The real number, so the arithmetic below is the
arithmetic that actually ran."""


def test_absent_overrides_fall_back_to_the_derived_fractions() -> None:
    """The default path, unchanged. A missing override must not be a boot failure — the
    fractions are a sane fallback, and every existing deployment relies on them."""
    reserve, kv_pool, source = _stated_pools(H200_ALLOCATABLE)

    assert source == "derived_fractions"
    # The figures the H200 actually logged, to the byte.
    assert int(reserve) == 8_105_484_091
    assert int(kv_pool) == 80_454_434_684


def test_stated_bytes_win_over_the_fractions(monkeypatch: pytest.MonkeyPatch) -> None:
    """The point of the change: an operator can state the budget and be obeyed."""
    monkeypatch.setenv(RESERVE_BYTES_ENV, "6000000000")
    monkeypatch.setenv(KV_POOL_BYTES_ENV, "90000000000")

    reserve, kv_pool, source = _stated_pools(H200_ALLOCATABLE)

    assert source == "stated_env"
    assert int(reserve) == 6_000_000_000
    assert int(kv_pool) == 90_000_000_000


def test_stating_one_pool_alone_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Half-stated is the dangerous case, so it is the one that raises.

    Deriving the other half would produce a split the operator did not choose and would not
    see — the two numbers are only meaningful together.
    """
    monkeypatch.setenv(RESERVE_BYTES_ENV, "6000000000")

    with pytest.raises(RuntimeError, match=KV_POOL_BYTES_ENV):
        _stated_pools(H200_ALLOCATABLE)


def test_pools_larger_than_the_device_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A budget the hardware cannot honour must fail at boot, not at the first allocation.

    This is the mistake a copied-and-pasted override makes: the DGX Spark's 90 GB KV pool on a
    smaller card. Caught here, it is a startup error naming both numbers; uncaught, it is an
    out-of-memory kill under load with nothing to point at.
    """
    monkeypatch.setenv(RESERVE_BYTES_ENV, "6000000000")
    monkeypatch.setenv(KV_POOL_BYTES_ENV, str(H200_ALLOCATABLE))

    with pytest.raises(RuntimeError, match="exceed the measured device"):
        _stated_pools(H200_ALLOCATABLE)


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_non_positive_pool_is_refused(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero is not "no limit" — it is a pool that can never be used."""
    monkeypatch.setenv(RESERVE_BYTES_ENV, value)
    monkeypatch.setenv(KV_POOL_BYTES_ENV, "1000")

    with pytest.raises(RuntimeError, match="must be positive"):
        _stated_pools(H200_ALLOCATABLE)


@pytest.mark.parametrize("value", ["6GB", "6_000_000_000.5", ""])
def test_a_non_integer_pool_is_refused(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Bytes, not a human-readable size. Accepting "6GB" would mean guessing whether the
    operator meant 10^9 or 2^30 — the exact GB/GiB confusion `base.toml` warns about."""
    monkeypatch.setenv(RESERVE_BYTES_ENV, value)
    monkeypatch.setenv(KV_POOL_BYTES_ENV, "1000")

    with pytest.raises(RuntimeError, match="integer byte counts"):
        _stated_pools(H200_ALLOCATABLE)
