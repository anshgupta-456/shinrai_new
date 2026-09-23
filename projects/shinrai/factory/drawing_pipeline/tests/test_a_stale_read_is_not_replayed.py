"""A cached read must not outlive the code that derived it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`read_cache` states its own contract: "Change any of them and this must
miss, because a hit would otherwise serve an answer the current pipeline
cannot produce." The key covered the pixels, the treatments, the engines,
the URLs and the dpi — everything about how the page was READ, and nothing
about how those detections become ROWS.

MEASURED 2026-09-22: `regions.form` began keeping each engine's own text
and `_ocr_row` began falling back to it, taking a page from 1 non-empty
row to 4 — including the `尺度1:1.5` token that resolves the drawing's
scale. Every cached entry still replayed the old rows, so a corpus re-run
would have shown none of it and quietly reported the old numbers as new.
"""
from __future__ import annotations

import pathlib

from drawing_pipeline.ocr import read_cache


def _key(tmp_path):
    page = {"image_path": str(tmp_path / "p.png"), "dpi": 200.0, "rotation": 0}
    return read_cache.key_for(page, {"paddle_url": "u", "uocr_url": "v"})


def test_the_identity_covers_how_rows_are_derived(tmp_path):
    ident = read_cache._identity()
    assert "derivation" in ident, "the key says nothing about how rows are made"
    assert ident["derivation"]


def test_changing_the_derivation_changes_the_key(tmp_path, monkeypatch):
    before = _key(tmp_path)
    real = read_cache._identity

    def moved():
        return {**real(), "derivation": "something else"}

    monkeypatch.setattr(read_cache, "_identity", moved)
    assert _key(tmp_path) != before, "a changed derivation still hit the cache"


def test_the_same_tree_gives_the_same_key(tmp_path):
    """It must be stable across processes or nothing ever hits."""
    assert _key(tmp_path) == _key(tmp_path)


def test_the_derivation_tracks_the_modules_that_make_rows():
    """Named, so the next person moving this logic knows to add their file."""
    assert read_cache.DERIVED_FROM
    for name in read_cache.DERIVED_FROM:
        assert (pathlib.Path(read_cache.__file__).parent / name).exists(), name
