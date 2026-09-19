"""§7A.6 — a stale lease must not hang the next run forever.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`release` runs on the happy path and on `__exit__` only. A SIGKILL, a power cut
or a crashed container leaves the lock directory behind — the very case
`test_killed_run_resumes_identically` contemplates. `acquire` was `while True`
with no timeout, so the next run never returned and said nothing.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from drawing_pipeline.runtime import lease as lease_mod
from drawing_pipeline.runtime.lease import PlaneLease


def _stale_lock(tmp_path: Path) -> Path:
    lock = tmp_path / "plane.lock"
    lock.mkdir(parents=True)
    (lock / "holder").write_text("job-that-died\n99999\n", encoding="utf-8")
    return lock


def test_a_held_lease_gives_up_loudly_instead_of_hanging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It waits, then names the holder and the remedy. It never blocks forever."""
    monkeypatch.setattr(lease_mod, "WAIT_S", 0.1)
    lock = _stale_lock(tmp_path)

    # Run it on a thread so that a REGRESSION fails this test instead of hanging
    # it -- an unbounded acquire would otherwise stall the whole suite, which is
    # how the original defect stayed invisible.
    box: dict = {}

    def attempt() -> None:
        try:
            PlaneLease(lock, "job-new").acquire()
            box["result"] = "acquired"
        except BaseException as exc:  # noqa: BLE001 - recorded, then asserted on
            box["error"] = exc

    worker = threading.Thread(target=attempt, daemon=True)
    started = time.perf_counter()
    worker.start()
    worker.join(timeout=10.0)
    elapsed = time.perf_counter() - started

    assert not worker.is_alive(), f"acquire() never returned ({elapsed:.1f}s) -- it hangs"
    assert box.get("result") != "acquired", "it must not steal a lock it did not take"
    assert isinstance(box.get("error"), TimeoutError), box
    message = str(box["error"])
    assert "job-that-died" in message, "the message names who holds it"
    assert str(lock) in message
    assert "single-slot" in message


def test_a_live_lease_is_never_stolen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reclaiming an occupied slot is worse than waiting: two jobs on a
    single-slot plane take the plane down (recorded 2026-09-15)."""
    monkeypatch.setattr(lease_mod, "WAIT_S", 0.1)
    monkeypatch.setattr(lease_mod, "STALE_S", 21600.0)
    lock = tmp_path / "plane.lock"

    with PlaneLease(lock, "job-a") as held:
        assert held.held is True
        with pytest.raises(TimeoutError):
            PlaneLease(lock, "job-b").acquire()
        assert lock.is_dir(), "job-a still holds it"
        assert "job-a" in (lock / "holder").read_text(encoding="utf-8")


def test_an_abandoned_lease_is_reclaimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Older than STALE_S means the run that took it is long gone."""
    monkeypatch.setattr(lease_mod, "WAIT_S", 0.5)
    monkeypatch.setattr(lease_mod, "STALE_S", 0.0)
    lock = _stale_lock(tmp_path)

    lease = PlaneLease(lock, "job-new")
    lease.acquire()
    assert lease.held is True
    assert "job-new" in (lock / "holder").read_text(encoding="utf-8")
    lease.release()


def test_an_uncontended_lease_is_immediate(tmp_path: Path) -> None:
    lock = tmp_path / "plane.lock"
    started = time.perf_counter()
    with PlaneLease(lock, "job-a") as held:
        assert held.held is True
    assert time.perf_counter() - started < 1.0
    assert not lock.exists(), "released on exit"
