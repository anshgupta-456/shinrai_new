"""Job envelope — fingerprint + canary + lease around a compute function."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from drawing_pipeline.runtime.cache import ResultCache
from drawing_pipeline.runtime.canary import canary_stamp
from drawing_pipeline.runtime.fingerprint import fingerprint
from drawing_pipeline.runtime.lease import PlaneLease


def dumps_ir(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str)


def run_job(
    job_id: str,
    compute_fn: Callable[[ResultCache], Any],
    *,
    cache: ResultCache,
    probes: dict[str, Callable[[], dict]],
    canary_runner: Callable[[], Any],
    lease_dir: Path,
    git_sha: str = "",
    tables: dict[str, str] | None = None,
    switches: dict[str, str] | None = None,
) -> dict[str, Any]:
    with PlaneLease(Path(lease_dir) / "plane.lock", job_id) as lease:
        before_fp = fingerprint(probes=probes, git_sha=git_sha, tables=tables, switches=switches)
        before_canary = canary_runner()
        result = compute_fn(cache)
        after_canary = canary_runner()
        after_fp = fingerprint(probes=probes, git_sha=git_sha, tables=tables, switches=switches)
        stamp = canary_stamp(before_canary, after_canary)
        return {
            "result": result,
            "plane_fingerprint_before": before_fp,
            "plane_fingerprint_after": after_fp,
            "canary_before": before_canary,
            "canary_after": after_canary,
            "canary_agrees": stamp["canary_agrees"],
            "suspect": stamp["suspect"],
            "plane_lease_held": lease.held,
        }
