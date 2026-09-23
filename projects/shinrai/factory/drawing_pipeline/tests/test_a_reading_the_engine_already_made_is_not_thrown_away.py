"""What PaddleOCR read on the full page is evidence, not scaffolding.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`form_regions` uses an engine's box to decide WHERE a region is and then
keeps only `paddle_bbox` / `uocr_bbox` — the box. The TEXT that engine
already read is dropped. `run_ladder` then re-reads each region CROP under
24 treatments, and `consensus.settle` needs two engines to agree within one
treatment before it records anything, so a region whose crop reads badly
comes back empty even though the page-context read was perfect.

MEASURED 2026-09-22 on `easy_drawing_1` page 1 — the sheet the truth file
calls "printed CAD, clean". PaddleOCR returned 65 detections including

    部品見積依頼書 · 見積先 · かねよし · 品名 · 25Ａ ·
    自動弁用ー特殊フランジ板 · 材質 · No1 · 数量 · 佐藤ガラステク · 5334

and the pipeline kept ONE string: `2026年2月28日10時52分`, the fax header
timestamp. Six regions, one with text. The same shape on its sibling pages:
73/45/11 raw detections → 1 non-empty row; 95/120/8 → 1.

The other lane measured the same loss from the cluster side and wrote it
down in `clusters.MIN_INK_PIXELS`: of the corpus's **1,237 unread regions,
only 330 are single ink clusters** — the other ~900 carry engine boxes, so
no ink floor governs them.

THIS IS A FALLBACK, NOT A VOTE. A settled ladder reading always wins: the
ladder read the crop under 24 treatments with two engines agreeing, which
is stronger evidence than one engine's single pass over a whole page. This
only fills a region the ladder left EMPTY, and says so in `text_source`.
"""
from __future__ import annotations

from drawing_pipeline.ocr import call as ocr_call


def _box(x0, y0, x1, y1, text, engine="paddle"):
    return {"bbox": (float(x0), float(y0), float(x1), float(y1)), "text": text, "engine": engine}


def _cluster(cid, x0, y0, x1, y1):
    return {"id": cid, "bbox": (float(x0), float(y0), float(x1), float(y1))}


def _regions(**kw):
    return ocr_call("regions.form", **kw)


# --- the region carries what the engine read --------------------------------

def test_a_region_keeps_the_text_its_engine_box_carried():
    out = _regions(paddle=(_box(10, 10, 90, 30, "SUS304"),),
                   clusters=(_cluster("c1", 12, 12, 88, 28),))
    assert len(out) == 1
    assert out[0]["engine_readings"], "the engine's own reading was discarded"
    assert out[0]["engine_readings"][0]["text"] == "SUS304"
    assert out[0]["engine_readings"][0]["source"] == "paddle"


def test_an_orphan_box_keeps_its_text_too():
    """A box with no ink cluster under it is still a region (`_make_orphan`),
    and it is the case where the engine is the ONLY witness."""
    out = _regions(paddle=(_box(10, 10, 90, 30, "t8"),))
    assert len(out) == 1
    assert [r["text"] for r in out[0]["engine_readings"]] == ["t8"]


def test_several_boxes_in_one_region_are_kept_in_reading_order():
    """Union-find merges boxes that share a cluster, so one region can hold
    `SUS304`, `No1` and `t8` — which is the line the sheet prints."""
    out = _regions(
        paddle=(_box(200, 10, 260, 30, "t8"), _box(10, 10, 90, 30, "SUS304"),
                _box(100, 10, 160, 30, "No1")),
        clusters=(_cluster("c1", 5, 8, 280, 32),),
    )
    assert len(out) == 1
    assert [r["text"] for r in out[0]["engine_readings"]] == ["SUS304", "No1", "t8"]


def test_a_blank_reading_is_not_kept():
    out = _regions(paddle=(_box(10, 10, 90, 30, "   "),),
                   clusters=(_cluster("c1", 12, 12, 88, 28),))
    assert out[0]["engine_readings"] == ()


def test_a_region_with_no_engine_box_has_no_readings():
    out = _regions(clusters=(_cluster("c1", 12, 12, 88, 28),))
    assert out[0]["engine_readings"] == ()


def test_the_region_id_does_not_change():
    """The ids key every reading downstream and feed the content cache."""
    out = _regions(paddle=(_box(10, 10, 90, 30, "SUS304"),),
                   clusters=(_cluster("c1", 12, 12, 88, 28),))
    assert out[0]["id"] == "r00012_00012", "the id is keyed on the CLUSTER extent"
    assert out[0]["final_bbox"] == (12.0, 12.0, 88.0, 28.0)


# --- and it fills a row the ladder left empty -------------------------------

def _row(region, settled_text):
    from drawing_pipeline.pipeline import _ocr_row

    # Real names: `settle` iterates the fixed TREATMENTS/ENGINES lists and
    # needs TWO engines agreeing within one treatment before it records a
    # vote, so an invented treatment name silently settles on nothing.
    readings = ({"treatment": "t1_original", "engine": "paddle", "text": settled_text},
                {"treatment": "t1_original", "engine": "paddle_en", "text": settled_text})
    return _ocr_row(region, {"readings": readings})


def test_an_empty_row_takes_the_page_context_reading():
    region = _regions(paddle=(_box(10, 10, 90, 30, "SUS304"),),
                      clusters=(_cluster("c1", 12, 12, 88, 28),))[0]
    row = _row(region, "")
    assert row["text"] == "SUS304"
    assert row["text_source"] == "page_context"
    assert row["normalized_text"]


def test_a_settled_reading_is_never_overruled():
    """The ladder read the crop 24 ways with two engines agreeing. One
    engine's single pass over a whole page does not outrank that."""
    region = _regions(paddle=(_box(10, 10, 90, 30, "WRONG"),),
                      clusters=(_cluster("c1", 12, 12, 88, 28),))[0]
    row = _row(region, "SUS304")
    assert row["text"] == "SUS304"
    assert row["text_source"] == "ladder"


def test_a_row_with_nothing_anywhere_stays_empty():
    region = _regions(clusters=(_cluster("c1", 12, 12, 88, 28),))[0]
    row = _row(region, "")
    assert row["text"] == ""
    assert row["text_source"] is None


# --- one account, not three -------------------------------------------------

def test_two_engines_reading_the_same_words_are_not_concatenated():
    """MEASURED, first version: keeping every source produced
    `御中 1#p cp 御中`, `樣 # 様` and `bero iron works be` — paddle and
    paddle_en reading the same line and both being joined."""
    out = _regions(
        paddle=(_box(10, 10, 90, 30, "御中"),),
        paddle_en=(_box(11, 11, 89, 29, "1#p cp", engine="paddle_en"),),
        clusters=(_cluster("c1", 12, 12, 88, 28),),
    )
    assert [r["text"] for r in out[0]["engine_readings"]] == ["御中"]


def test_the_highest_priority_source_wins():
    out = _regions(
        paddle_en=(_box(10, 10, 90, 30, "SUS304", engine="paddle_en"),),
        uocr=(_box(11, 11, 89, 29, "<table><tr><td>", engine="uocr"),),
        clusters=(_cluster("c1", 12, 12, 88, 28),),
    )
    assert [r["text"] for r in out[0]["engine_readings"]] == ["SUS304"]


def test_a_lower_source_is_used_when_it_is_the_only_one():
    out = _regions(uocr=(_box(10, 10, 90, 30, "t3.2", engine="uocr"),),
                   clusters=(_cluster("c1", 12, 12, 88, 28),))
    assert [r["text"] for r in out[0]["engine_readings"]] == ["t3.2"]


def test_several_boxes_from_one_engine_still_join():
    """The point of joining at all: `SUS304`, `No1`, `t8` is one line."""
    out = _regions(
        paddle=(_box(200, 10, 260, 30, "t8"), _box(10, 10, 90, 30, "SUS304"),
                _box(100, 10, 160, 30, "No1")),
        paddle_en=(_box(12, 12, 258, 28, "SUS3O4 Nol t8", engine="paddle_en"),),
        clusters=(_cluster("c1", 5, 8, 280, 32),),
    )
    assert [r["text"] for r in out[0]["engine_readings"]] == ["SUS304", "No1", "t8"]


def test_one_box_is_read_once_however_many_clusters_it_covers():
    """`form_regions` appends each engine box to EVERY ink cluster it
    overlaps. MEASURED: a line spanning three clusters came back as
    `電機工業 ㈱ 電機工業 ㈱ 電機工業 ㈱` — one detection, three times."""
    out = _regions(
        paddle=(_box(10, 10, 290, 30, "電機工業 ㈱"),),
        clusters=(_cluster("c1", 12, 12, 90, 28), _cluster("c2", 100, 12, 180, 28),
                  _cluster("c3", 200, 12, 288, 28)),
    )
    assert len(out) == 1, "the boxes should have merged into one region"
    assert [r["text"] for r in out[0]["engine_readings"]] == ["電機工業 ㈱"]
