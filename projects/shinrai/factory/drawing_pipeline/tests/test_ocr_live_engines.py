"""§4.2 2c — the engine wiring table, and the one property that makes it work.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

PaddleOCR-japan does not read Latin, it TRANSLITERATES it, at high confidence,
so nothing downstream can tell a reading from a garbling. Measured on page 1 of
`013-260303-4586-HT`, whole page, same image:

    auto  59 items  'TEL048-2229830'    '1332-0011'
    japan 59 items  'TEL048-2229830'    '1332-0011'     <- byte-identical to auto
    en    29 items  '048 - 222 - 9830'  'T3320011'      <- the numbers survive

`language="auto"` exists on the server but decides PER REQUEST from cjk_ratio,
so a page mixing Japanese prose with Latin fields stays on the JA engine and
those fields are destroyed -- which is why `auto` and `japan` agree exactly
above. Asking for both engines is the fix, and PaddleOCR answers in ~1 s against
Unlimited-OCR's ~12.5 s, so the third reader is nearly free.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.ocr.live import _wire, readers
from drawing_pipeline.ocr.region_refiner import ENGINES, engines_for, TREATMENTS


def test_the_latin_engine_actually_asks_for_the_latin_engine():
    """THE property. A mutation pointing `paddle_en` back at the JA engine
    survived every other test in this tree -- it reads as a second opinion while
    silently being the same opinion, which is worse than not having it."""
    wire = _wire()
    assert wire["paddle_en"]["fields"]["language"] == "en"
    assert wire["paddle"]["fields"]["language"] != "en", "the two must differ"
    assert wire["paddle_en"]["fields"] is not wire["paddle"]["fields"]


def test_both_paddle_engines_share_one_server_and_one_parser():
    """It is the same PaddleOCR deployment with both models baked in
    (`SHINRAI_OCR_LANGS=japan,en`), so it is one endpoint and one response
    shape -- not a second service to stand up."""
    wire = _wire()
    assert wire["paddle_en"]["endpoint"] is wire["paddle"]["endpoint"]
    assert wire["paddle_en"]["parse"] is wire["paddle"]["parse"]


def test_the_latin_engine_is_reachable_at_the_paddle_url():
    """A URL is bound per engine name; an unbound name posts nowhere and would
    contribute silent nothings on every rung."""
    live = readers(object(), paddle_url="http://paddle:1", uocr_url="http://uocr:2")
    assert live.urls["paddle_en"] == "http://paddle:1"
    assert live.urls["paddle"] == "http://paddle:1"
    assert live.urls["uocr"] == "http://uocr:2"


def test_every_engine_in_the_grid_has_a_wire():
    """ENGINES drives the grid and `settle`'s columns; an engine without a row
    here would raise on the first post of a corpus run."""
    wire = _wire()
    for engine in ENGINES:
        assert engine in wire, engine


def test_the_cheap_engines_read_every_rung():
    """Both Paddle engines answer in ~1 s, so nothing is gained by skipping
    rungs for them -- only Unlimited-OCR is rationed."""
    for treatment in TREATMENTS:
        assert "paddle" in engines_for(treatment)
        assert "paddle_en" in engines_for(treatment)


def test_live_parser_accepts_the_pipeline_page_dictionary():
    """pipeline._from_raster returns a dict, while linear8's parser expects
    PageRaster.page_number. The transport must bridge that seam before posting
    48 treatments that all get discarded with AttributeError."""
    page = {
        "page_id": "page_001",
        "page_number": 1,
        "page_size": (800, 600),
        "dpi": 200.0,
    }

    def post(_url, _fields, _png):
        return {
            "results": [
                {
                    "text": "306",
                    "bbox": [100, 400, 160, 430],
                    "confidence": 0.99,
                }
            ]
        }

    live = readers(page, paddle_url="http://paddle:1", post=post)
    rows = live.read_page(
        "t1_original",
        "paddle",
        np.full((600, 800), 255, dtype=np.uint8),
    )
    assert rows and rows[0]["text"] == "306"
    assert live.calls[-1]["error"] is None


def test_original_read_asks_each_configured_reader_once():
    from drawing_pipeline.ocr.live import original

    page = {"page_id": "page_001", "page_number": 1}
    seen = []

    def post(_url, fields, _png):
        language = fields.get("language", "uocr")
        seen.append(language)
        if language == "uocr":
            return {"items": []}
        return {
            "results": [
                {
                    "text": "306" if language == "en" else "長穴",
                    "bbox": [10, 10, 40, 24],
                    "confidence": 0.98,
                }
            ]
        }

    out = original(
        page,
        image=np.full((80, 100), 255, dtype=np.uint8),
        paddle_url="http://paddle:1",
        uocr_url="http://uocr:2",
        post=post,
    )
    assert set(out) >= {"paddle", "paddle_en", "uocr", "calls"}
    assert tuple(row["text"] for row in out["paddle"]) == ("長穴",)
    assert tuple(row["text"] for row in out["paddle_en"]) == ("306",)
    assert sorted(seen) == ["auto", "en", "uocr"]
    assert len(out["calls"]) == 3
