"""§7A unit gates for fingerprint, lease, isolate, cache."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from drawing_pipeline.runtime.cache import ResultCache, cache_key
from drawing_pipeline.runtime.fingerprint import fingerprint
from drawing_pipeline.runtime.isolate import isolate
from drawing_pipeline.runtime.lease import PlaneLease


def test_fingerprint_records_a_down_service_as_down_not_omitted() -> None:
    def boom() -> dict:
        raise ConnectionError("uocr :1")

    fp = fingerprint(
        probes={"paddle": lambda: {"up": True, "version": "2.10", "p50_ms": 12}, "uocr": boom},
        git_sha="abc",
        tables={"kfactor": "v3"},
        switches={"FACTORY_PAGE_TRIAGE": "1"},
    )
    assert fp["plane"]["paddle"]["up"] is True
    assert fp["plane"]["uocr"]["up"] is False
    assert "uocr" in fp["plane"]
    assert fp["git_sha"] == "abc"
    assert fp["tables"]["kfactor"] == "v3"


def test_cache_key_includes_model_version(tmp_path: Path) -> None:
    a = cache_key("img", "none", "uocr", "model-a", "t1")
    b = cache_key("img", "none", "uocr", "model-b", "t1")
    assert a != b
    cache = ResultCache(tmp_path)
    cache.put(a, {"n": 1})
    assert cache.get(b) is None
    assert cache.get(a) == {"n": 1}


def test_lease_second_job_waits_never_degrades(tmp_path: Path) -> None:
    order: list[str] = []

    def holder() -> None:
        with PlaneLease(tmp_path / "lock", "job-1") as lease:
            order.append("held")
            assert lease.held is True
            time.sleep(0.15)
        order.append("released")

    def waiter() -> None:
        time.sleep(0.03)
        with PlaneLease(tmp_path / "lock", "job-2") as lease:
            order.append("acquired")
            assert lease.held is True

    t1 = threading.Thread(target=holder)
    t2 = threading.Thread(target=waiter)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert order == ["held", "released", "acquired"]


def test_producer_failure_is_empty_collection_not_a_failed_page() -> None:
    def boom() -> tuple:
        raise RuntimeError("sam missing")

    result = isolate("producer", "sam", boom)
    assert result["value"] == ()
    assert result["errors"]
    assert result["level"] == "producer"
