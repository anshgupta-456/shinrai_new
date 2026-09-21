"""P1 — the 650 s/page read is paid once, then replayed.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED: a real page costs ~650 s in READ — `region_refiner` states it and a
live run confirms it ("24 rungs x ~27 s at its generation cap... or the
acceptance of ~28 h for 160 pages"), and `ladder_corpus` corrects even that
upward: the census of all 160 pages is 31,017 ink clusters, median 78, max
13,090, so the real figure is several days.

`runtime/cache.py::ResultCache`, `cache_key` and `envelope.py::run_job` were
written for exactly this and are unit-tested — and **nothing on the job path
imports them**. The only `runtime` module `pipeline.py` used was `isolate`.
That is the tenth registered-but-unreachable operator in this tree, and it is
the one that makes every other measurement unaffordable.

A read is identified by the PIXELS plus everything that could change the
answer: which rungs ran, which engines answered, and where they live. Change
any of those and the cache must miss.
"""
from __future__ import annotations

import json

import pytest

from drawing_pipeline.ocr import call as ocr_call
from drawing_pipeline.pipeline import call


def _page(fill=255):
    import numpy as np

    page = np.full((60, 80), fill, dtype="uint8")
    page[20:40, 25:55] = 0
    return page


def _counting_readers():
    """Stand-in engines that record every call the ladder makes."""
    calls = []

    def read_page(*args, **kwargs):
        calls.append("page")
        return ({"text": "30", "bbox": (10.0, 10.0, 30.0, 20.0)},)

    def read_sheet(*args, **kwargs):
        calls.append("sheet")
        return {}

    return {"read_page": read_page, "read_sheet": read_sheet}, calls


def _run(page, cache_dir, readers):
    return call("pipeline.run", "job_cache",
                pages=({"gray": page, "binary": page, "dpi": 200.0},),
                readers=readers, read_cache_dir=str(cache_dir))


def test_a_second_read_of_the_same_page_calls_no_engine(tmp_path):
    """The whole point: the second run must not touch a reader at all."""
    page = _page()

    readers_a, calls_a = _counting_readers()
    first = _run(page, tmp_path, readers_a)
    assert calls_a, "the first read must actually do the work"

    readers_b, calls_b = _counting_readers()
    second = _run(page, tmp_path, readers_b)
    assert calls_b == [], f"the second read issued {len(calls_b)} engine calls"

    assert second["pages"][0]["ocr"] == first["pages"][0]["ocr"]


def test_a_different_page_misses_the_cache(tmp_path):
    readers_a, _ = _counting_readers()
    _run(_page(255), tmp_path, readers_a)

    readers_b, calls_b = _counting_readers()
    _run(_page(200), tmp_path, readers_b)          # different pixels
    assert calls_b, "different pixels must re-read"


@pytest.mark.parametrize("field", ["treatments", "engines"])
def test_a_changed_ladder_misses_the_cache(tmp_path, monkeypatch, field):
    """A cache that survives a change to WHICH rungs ran, or WHICH engines
    answered, would serve an answer the current pipeline cannot produce."""
    import drawing_pipeline.ocr.read_cache as rc

    page = _page()
    readers_a, _ = _counting_readers()
    _run(page, tmp_path, readers_a)

    was = rc._identity()
    monkeypatch.setattr(rc, "_identity", lambda: {**was, field: "changed"})

    readers_b, calls_b = _counting_readers()
    _run(page, tmp_path, readers_b)
    assert calls_b, f"a changed {field} set must re-read"


def test_no_cache_dir_means_todays_behaviour(tmp_path):
    """Absent configuration must change nothing — the sidecar keeps working."""
    page = _page()
    readers_a, calls_a = _counting_readers()
    readers_b, calls_b = _counting_readers()
    call("pipeline.run", "j1", pages=({"gray": page, "binary": page, "dpi": 200.0},), readers=readers_a)
    call("pipeline.run", "j2", pages=({"gray": page, "binary": page, "dpi": 200.0},), readers=readers_b)
    assert calls_a and calls_b, "without a cache dir both runs must read"


def test_the_cache_is_the_one_in_runtime_not_a_second_one():
    """`ResultCache` and `cache_key` already exist. Do not grow a rival."""
    import inspect

    import drawing_pipeline.ocr.read_cache as rc

    src = inspect.getsource(rc)
    assert "ResultCache" in src and "cache_key" in src
    assert "def cache_key" not in src, "the key function must be reused, not redefined"


def test_a_cached_entry_is_plain_json_on_disk(tmp_path):
    """Content-addressed and inspectable — §7A.3 is 'evidence is immutable and
    content-addressed', which is no use if it is a pickle."""
    readers, _ = _counting_readers()
    _run(_page(), tmp_path, readers)
    written = tuple(tmp_path.rglob("*.json"))
    assert written, "nothing was cached"
    body = json.loads(written[0].read_text(encoding="utf-8"))
    assert "ocr" in body


def test_numpy_pixels_never_reach_the_cache(tmp_path):
    """Only the DERIVED read is cached. The page's arrays are not evidence,
    they are input, and a 527 KB IR is already large enough."""
    readers, _ = _counting_readers()
    _run(_page(), tmp_path, readers)
    body = json.loads(tuple(tmp_path.rglob("*.json"))[0].read_text(encoding="utf-8"))
    for banned in ("gray", "binary", "rgb", "variants"):
        assert banned not in body
