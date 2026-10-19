"""Documents are parsed in separate processes: no two share PDFium, and a crash costs only its own document."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.parse_pool import ProcessParser

TESTS = str(Path(__file__).resolve().parent)


def _pool(inner: str, workers: int = 2) -> ProcessParser:
    p = ProcessParser(workers=workers, inner=f"pool_support:{inner}", extra_sys_path=[TESTS])
    p.warm()
    return p


def test_a_document_is_parsed_in_another_process() -> None:
    import os

    pool = _pool("Echo")
    doc = pool.parse(b"abc", "a.txt")
    assert doc.text.startswith("a.txt:3:pid") and f"pid{os.getpid()}" not in doc.text


def test_two_documents_at_once_run_in_two_processes() -> None:
    pool = _pool("Slow", workers=2)
    out: list[str] = []
    threads = [threading.Thread(target=lambda: out.append(pool.parse(b"x", "s.txt").text)) for _ in range(2)]
    start = time.monotonic()
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert time.monotonic() - start < 1.4, "two documents queued behind each other"
    assert len({o.split("pid")[1] for o in out}) == 2


def test_a_crashing_worker_costs_only_its_document_and_is_replaced() -> None:
    pool = _pool("Boom", workers=1)
    with pytest.raises(GuardRejection) as err:
        pool.parse(b"x", "crash.bin")
    assert err.value.status_code == 503
    assert pool.parse(b"abc", "after.txt").text.startswith("after.txt:3"), "the replacement worker takes the next document"


def test_a_guard_rejection_keeps_its_status_and_a_plain_bug_is_an_error() -> None:
    pool = _pool("Boom", workers=1)
    with pytest.raises(GuardRejection) as err:
        pool.parse(b"x", "reject.bin")
    assert (err.value.status_code, err.value.detail_en, err.value.detail_ja) == (422, "no", "いいえ")
    with pytest.raises(RuntimeError, match="ValueError"):
        pool.parse(b"x", "bug.bin")


def test_a_crash_that_does_not_repeat_is_retried_and_the_document_is_read(tmp_path) -> None:
    pool = _pool("Flaky", workers=1)
    doc = pool.parse(b"abc", f"flaky:{tmp_path / 'flag'}")
    assert doc.text.endswith(":3:" + doc.text.split(":")[-1]) and ":3:pid" in doc.text, "the retry read the document"


def test_a_stuck_document_is_stopped_and_the_next_one_still_reads() -> None:
    pool = _pool("Hang", workers=1)
    pool.timeout_s = 2
    start = time.monotonic()
    with pytest.raises(GuardRejection) as err:
        pool.parse(b"x", "hang.bin")
    assert err.value.status_code == 503 and time.monotonic() - start < 30
    assert pool.parse(b"abc", "after.txt").text.startswith("after.txt:3"), "the replacement worker takes the next document"


def test_a_worker_is_replaced_after_its_quota_of_documents() -> None:
    pool = _pool("Echo", workers=1)
    pool.recycle_after = 2
    pids = [pool.parse(b"x", f"d{i}.txt").text.split("pid")[1] for i in range(4)]
    assert pids[0] == pids[1] and pids[2] == pids[3] and pids[1] != pids[2], pids
