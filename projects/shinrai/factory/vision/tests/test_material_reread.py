"""material_reread — the gauge sets material cost, so it is worth a second look.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every string here is a real read from the customer corpus (2026-09-06, 200 dpi page,
title-block crop at 4x). The failure it prevents is concrete: normaldrawing_1 was emitted
11 mm thick for a sheet that says `材 料：3.2t`.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from engineering_parser import material_reread as mr  # noqa: E402


def _region(text, box):
    return {"id": "r", "page": 1, "bbox": list(box), "text": text}


# ── the gauge itself ─────────────────────────────────────────────────────────

def test_the_labelled_gauge_is_read_by_the_parser_this_product_already_uses():
    """easy_drawing_1's real title-block crop. `Ł8` is its `t8`, and 8 mm is the
    thickness of the solid the customer sent."""
    assert mr.gauge_from_text("材質 ヨUド304 No1 Ł8 数量 1粒") == 8.0
    assert mr.gauge_from_text("SPHC 3.2t") == 3.2


def test_an_unlabelled_gauge_is_recovered_only_by_landing_on_stock():
    """normaldrawing_1's real crop. `3,21` is `3.2t` with its `t` and decimal scanned
    away; 3.2 is a stock gauge and the `3` of `3枚` (three pieces) is not."""
    assert mr.gauge_from_text("数 3枚 3,21 - 考 --/ - と") == 3.2


def test_counts_in_a_title_block_are_never_gauges():
    """The measured false positive: an earlier cut returned 1.0 here, from `No1`."""
    assert mr.gauge_from_text("数量 3枚 No1 1粒") is None
    assert mr.gauge_from_text("品名 25A 数量 1") is None


def test_a_scale_ratio_is_not_a_gauge():
    assert mr.gauge_from_text("尺度1：1.5 80 62") is None


def test_a_stated_gauge_is_never_snapped_away():
    """3.5 is 9 % from stock 3.2. A drawing that says 3.5 means 3.5, and the mill will be
    asked for it."""
    assert mr.gauge_from_text("材料 3.5t") == 3.5
    assert mr.snap_to_standard_gauge(3.5) == (3.5, False)
    assert mr.snap_to_standard_gauge(3.21) == (3.2, True)


# ── finding the block ────────────────────────────────────────────────────────

def test_the_block_is_found_by_its_furniture_not_by_the_material_word():
    """The measured point: on normaldrawing_1 the material LINE comes back `178：係` —
    label and gauge together, unrecognisable. Its neighbours survive and locate it."""
    regions = [
        _region("量：3枚", (920, 596, 1100, 660)),
        _region("178：係", (980, 830, 1130, 890)),
        _region("備考", (600, 1060, 700, 1120)),
        _region("1150", (3617, 4301, 3819, 4394)),
    ]
    found = [r["text"] for r in mr.title_block_regions(regions)]
    assert "量：3枚" in found and "備考" in found
    assert "1150" not in found


def test_english_title_blocks_are_found_too():
    regions = [_region("MATERIAL", (10, 10, 90, 30)), _region("QTY", (10, 40, 60, 60))]
    assert len(mr.title_block_regions(regions)) == 2


def test_junk_in_the_region_list_is_skipped():
    assert mr.title_block_regions(["x", None, {}, {"bbox": [1, 2], "text": "材料"}]) == []


# ── degradation ──────────────────────────────────────────────────────────────

def test_no_reader_and_no_block_are_notes_not_failures():
    assert mr.reread_material_gauge([], None) == (None, ["no_reader"])
    gauge, notes = mr.reread_material_gauge([_region("1150", (0, 0, 10, 10))], lambda b, z: "")
    assert gauge is None and "no_title_block" in notes


def test_a_reader_that_raises_costs_the_gauge_not_the_job():
    def boom(box, zoom):
        raise TimeoutError("sidecar")

    gauge, notes = mr.reread_material_gauge([_region("材料", (10, 10, 90, 30))], boom)
    assert gauge is None and "reader_failed" in notes


def test_the_crop_is_tight_around_the_block():
    """At PAD_X 6.0 the crop reached most of the sheet and the zoom bought nothing,
    because the glyphs stayed the same fraction of the image."""
    seen = {}

    def reader(box, zoom):
        seen["box"] = box
        seen["zoom"] = zoom
        return "材料 3.2t"

    gauge, _ = mr.reread_material_gauge([_region("材料", (1000, 1000, 1100, 1040))], reader)
    assert gauge == 3.2
    x0, y0, x1, y1 = seen["box"]
    assert (x1 - x0) < 400 and (y1 - y0) < 200, seen["box"]
    assert seen["zoom"] > 1


def test_the_switch_is_registered():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_MATERIAL_REREAD" in ALLOWED_SWITCHES
    assert mr.material_reread_enabled() is True
