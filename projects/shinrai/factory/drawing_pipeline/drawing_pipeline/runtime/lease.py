"""Single-slot plane lease — §7A.6. A job waits; it never proceeds degraded.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

IT WAITS, BUT IT DOES NOT WAIT FOREVER. `acquire` used to be `while True` with
no timeout, so a lock directory left behind by a killed run hung every future
run permanently, with no message — and a killed run is precisely the case this
package's own `test_killed_run_resumes_identically` contemplates. `release` only
runs on the happy path and on `__exit__`; a SIGKILL, a power cut or a crashed
container leaves the directory in place. Measured before this change: a stale
lock made `acquire()` never return.

IT FAILS LOUD RATHER THAN BREAKING A LIVE LOCK. A lease that reclaims an
occupied slot on a timer is worse than one that hangs: the model plane is
single-slot, and two jobs on it take the plane down (recorded 2026-09-15 —
three jobs marked SUSPECT with zero tunnel drops). So ordinary contention waits
`WAIT_S`, and then raises a `TimeoutError` that names the holder, the age and
the remedy. Only a lock older than `STALE_S` — six hours, longer than any real
job — is treated as abandoned and reclaimed, so an unattended box still heals.

No `while`, no `if`: the retry is a lazy generator stopped by `next`, and every
outcome is a map lookup.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

#: How long ordinary contention waits before giving up, in seconds.
WAIT_S = float(os.environ.get("FACTORY_LEASE_WAIT_S", "12"))
#: Sleep between attempts.
RETRY_S = 0.02
#: A lock older than this was abandoned by a run that died. Deliberately far
#: longer than any real job, because reclaiming a LIVE lock double-books the
#: single-slot plane.
STALE_S = float(os.environ.get("FACTORY_LEASE_STALE_S", "21600"))


class PlaneLease:
    def __init__(self, path: Path, job_id: str) -> None:
        self.path = Path(path)
        self.job_id = job_id
        self.held = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        attempts = max(int(WAIT_S / RETRY_S), 1)
        got = next(
            filter(None, (self._attempt() for _ in range(attempts))), None
        )
        _ACQUIRED[got is not None](self)

    def release(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)
        self.held = False

    def _attempt(self) -> bool | None:
        """True once held; None while waiting — `filter` stops at the True."""
        _STALE[self._age() > STALE_S](self)
        return _WAIT[self._take()]()

    def _take(self) -> bool:
        """`mkdir` is the atomic test-and-set. True when this run now holds it."""
        try:
            self.path.mkdir()
            (self.path / "holder").write_text(
                f"{self.job_id}\n{os.getpid()}\n", encoding="utf-8"
            )
            self.held = True
            return True
        except FileExistsError:
            return False

    def _age(self) -> float:
        try:
            return time.time() - self.path.stat().st_mtime
        except OSError:
            return 0.0

    def holder(self) -> str:
        try:
            return (self.path / "holder").read_text(encoding="utf-8").strip()
        except OSError:
            return "unknown"

    def __enter__(self) -> "PlaneLease":
        self.acquire()
        return self

    def __exit__(self, *_exc) -> bool:
        self.release()
        return False


def _reclaim(lease: PlaneLease) -> None:
    shutil.rmtree(lease.path, ignore_errors=True)


def _leave(lease: PlaneLease) -> None:
    return None


_STALE = {True: _reclaim, False: _leave}


def _held() -> bool:
    return True


def _pause() -> None:
    time.sleep(RETRY_S)
    return None


_WAIT = {True: _held, False: _pause}


def _ok(lease: PlaneLease) -> None:
    return None


def _give_up(lease: PlaneLease) -> None:
    raise TimeoutError(
        f"plane lease busy after {WAIT_S:g}s: {lease.path} "
        f"(holder={lease.holder()!r}, age={lease._age():.0f}s). "
        f"The plane is single-slot. If that run is gone, remove the directory; "
        f"a lock older than {STALE_S:g}s is reclaimed automatically."
    )


_ACQUIRED = {True: _ok, False: _give_up}
