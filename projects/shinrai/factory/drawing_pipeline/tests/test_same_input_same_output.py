"""§7A.1 — same input, same output, including a fresh process.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from drawing_pipeline.runtime.cache import ResultCache
from drawing_pipeline.runtime.envelope import dumps_ir, run_job


def _job(cache: ResultCache) -> dict:
    pages = ("page_001", "page_002")
    out = []
    for page in pages:
        key = cache.key(page, "none", "stub", "model-v1", "tables-v1")
        hit = cache.get(key)
        value = hit or {"page": page, "holes": 2, "t": 3.2}
        cache.put(key, value)
        out.append(value)
    return {"pages": out}


def test_same_input_same_output(tmp_path: Path) -> None:
    cache = ResultCache(tmp_path / "cache")
    probes = {"paddle": lambda: {"up": True, "version": "stub", "p50_ms": 0}}
    canary = lambda: {"text": "3.2t"}
    first = run_job(
        "job-a",
        _job,
        cache=cache,
        probes=probes,
        canary_runner=canary,
        lease_dir=tmp_path / "lease",
    )
    second = run_job(
        "job-a",
        _job,
        cache=cache,
        probes=probes,
        canary_runner=canary,
        lease_dir=tmp_path / "lease",
    )
    assert dumps_ir(first["result"]) == dumps_ir(second["result"])
    script = Path(__file__).with_name("_fresh_process_job.py")
    env_cache = tmp_path / "fresh-cache"
    env_lease = tmp_path / "fresh-lease"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            str(env_cache),
            str(env_lease),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    fresh = proc.stdout.strip()
    assert fresh == dumps_ir(first["result"])
