"""§7A.3 — a killed run resumes identically from the content-addressed cache."""
from __future__ import annotations

from pathlib import Path

from drawing_pipeline.runtime.cache import ResultCache
from drawing_pipeline.runtime.envelope import dumps_ir, run_job


class Killed(RuntimeError):
    """Stand-in for a process death mid-job."""


def _pages(cache: ResultCache, kill_after: str | None) -> dict:
    out = []
    for page in ("page_001", "page_002"):
        key = cache.key(page, "none", "stub", "model-v1", "tables-v1")
        hit = cache.get(key)
        value = hit or {"page": page, "read": True}
        cache.put(key, value)
        out.append(value)
        if kill_after == page:
            raise Killed(page)
    return {"pages": out}


def test_killed_run_resumes_identically(tmp_path: Path) -> None:
    cache = ResultCache(tmp_path / "cache")
    probes = {"paddle": lambda: {"up": True, "version": "stub", "p50_ms": 0}}
    canary = lambda: {"text": "3.2t"}
    lease = tmp_path / "lease"

    try:
        run_job(
            "job-kill",
            lambda c: _pages(c, kill_after="page_001"),
            cache=cache,
            probes=probes,
            canary_runner=canary,
            lease_dir=lease,
        )
    except Killed:
        pass

    resumed = run_job(
        "job-kill",
        lambda c: _pages(c, kill_after=None),
        cache=cache,
        probes=probes,
        canary_runner=canary,
        lease_dir=lease,
    )
    fresh_cache = ResultCache(tmp_path / "fresh")
    uninterrupted = run_job(
        "job-full",
        lambda c: _pages(c, kill_after=None),
        cache=fresh_cache,
        probes=probes,
        canary_runner=canary,
        lease_dir=tmp_path / "lease-full",
    )
    assert dumps_ir(resumed["result"]) == dumps_ir(uninterrupted["result"])
    assert cache.get(cache.key("page_001", "none", "stub", "model-v1", "tables-v1")) is not None
