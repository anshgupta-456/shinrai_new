"""Fresh-process helper for test_same_input_same_output."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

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


def main() -> None:
    cache_dir, lease_dir = Path(sys.argv[1]), Path(sys.argv[2])
    result = run_job(
        "job-a",
        _job,
        cache=ResultCache(cache_dir),
        probes={"paddle": lambda: {"up": True, "version": "stub", "p50_ms": 0}},
        canary_runner=lambda: {"text": "3.2t"},
        lease_dir=lease_dir,
    )
    sys.stdout.write(dumps_ir(result["result"]))


if __name__ == "__main__":
    main()
