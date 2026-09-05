"""CADIMPROVEMENTPLAN20260828 §3.2 — re-reading each callout at native resolution.

The page is downscaled because the PAGE is big; the callout never was. A 300 dpi A3
sheet is shrunk to the detector cap before anything is recognised, which puts a "Ø10"
at ~18 px and produces the characteristic corruptions already recorded in
``imageprep.fit_for_detector`` (Ø120 → "20 mm", "1 2D mm"). Cropping the callout out of
the ORIGINAL pixels removes the reason it was ever shrunk.

What is testable off the box is the part that decides whether the second look helps or
merely costs: which regions are worth a crop, what rectangle each crop is, and how the
two reads combine. The recall number belongs to the val set on the box.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from engineering_parser.callout_ocr import (
    CalloutCrop,
    CalloutRead,
    crop_box,
    looks_like_a_callout,
    merge_callout_reads,
    read_callouts,
    select_callouts,
)
from engineering_parser.dimensions import parse_dimensions_with_callout_reread
from factory_kernel.merge import OcrDimension, parse_ocr_dimensions

PAGE = {"page_width": 2000, "page_height": 1400}


def _region(rid, text, bbox, conf=None, page=1):
    r = {"id": rid, "text": text, "bbox": list(bbox), "page": page}
    if conf is not None:
        r["confidence"] = conf
    return r


# ── the candidate filter ────────────────────────────────────────────────────

def test_a_short_dimension_shaped_string_is_a_candidate():
    for text in ("Ø10", "120", "R5", "t=3.2", "M8", "C1", "4-ø7"):
        assert looks_like_a_callout(text), text


def test_prose_and_title_block_text_are_not_candidates():
    """Digits misread as letters is what we are undoing — a paragraph is not that."""
    for text in ("", "   ", "材質", "SHRISTYVERSE CO LTD", "図面番号 A-1332-0011 TEL 048-222-9830"):
        assert not looks_like_a_callout(text), text


def test_the_length_cap_is_what_separates_a_callout_from_a_note():
    assert looks_like_a_callout("Ø10 THRU 4 HOLES")
    assert not looks_like_a_callout("Ø10 THRU 4 HOLES ON A 120 P.C.D AS SHOWN ABOVE")


# ── the crop rectangle ──────────────────────────────────────────────────────

def test_the_crop_is_padded_around_the_region():
    """A glyph flush against the crop edge reads as a different glyph."""
    box = crop_box([100, 200, 140, 220], **PAGE)
    left, top, right, bottom = box
    assert left < 100 and top < 200 and right > 140 and bottom > 220


def test_padding_is_proportional_with_a_floor():
    small = crop_box([100, 100, 104, 104], **PAGE)
    large = crop_box([100, 100, 500, 300], **PAGE)
    assert small[0] == 96, "a fixed pad would be useless on a large callout"
    assert large[0] == 0 or (100 - large[0]) > 4, "a proportional pad on a large box"


def test_the_crop_never_leaves_the_page():
    box = crop_box([0, 0, 30, 20], page_width=100, page_height=80)
    assert box[0] >= 0 and box[1] >= 0
    box = crop_box([70, 60, 99, 79], page_width=100, page_height=80)
    assert box[2] <= 100 and box[3] <= 80


def test_an_inverted_bbox_is_normalised_not_refused():
    assert crop_box([140, 220, 100, 200], **PAGE) == crop_box([100, 200, 140, 220], **PAGE)


def test_a_degenerate_or_malformed_bbox_is_skipped():
    """A bad region from any upstream lane skips the re-read; it never raises."""
    assert crop_box([10, 10, 10, 10], **PAGE) is None
    assert crop_box([], **PAGE) is None
    assert crop_box(["a", "b", "c", "d"], **PAGE) is None


# ── the selection policy ────────────────────────────────────────────────────

def test_a_callout_that_produced_no_dimension_is_re_read():
    """A rotated Ø10 whose digits were lost entirely — the honest failure."""
    crops = select_callouts([_region("r1", "Ø", (10, 10, 60, 30))], **PAGE)
    assert [c.reason for c in crops] == ["unparsed"]
    assert crops[0].region_id == "r1"


def test_a_low_confidence_read_is_re_read_even_though_it_parsed():
    crops = select_callouts([_region("r1", "Ø10", (10, 10, 60, 30), conf=0.41)], **PAGE)
    assert [c.reason for c in crops] == ["low_confidence"]


def test_a_clean_confident_read_is_left_alone():
    """No failure to fix — a re-read can only cost time or invent a disagreement."""
    assert select_callouts([_region("r1", "Ø10", (10, 10, 60, 30), conf=0.99)], **PAGE) == []


def test_a_region_with_no_confidence_at_all_is_trusted_when_it_parsed():
    """Most lanes report no per-region score; that must not re-read the whole sheet."""
    assert select_callouts([_region("r1", "120mm", (10, 10, 60, 30))], **PAGE) == []


def test_non_callout_regions_are_never_cropped():
    assert select_callouts([_region("r1", "株式会社シュリスティバース", (10, 10, 400, 40))], **PAGE) == []


def test_the_crop_budget_drops_the_most_promising_last():
    regions = [
        _region("good", "Ø10", (0, 0, 40, 20), conf=0.79),
        _region("bad", "Ø", (0, 40, 40, 60), conf=0.10),
    ]
    crops = select_callouts(regions, max_crops=1, **PAGE)
    assert [c.region_id for c in crops] == ["bad"], "worst-first, so the cap drops the tail"


def test_selection_survives_junk_in_the_region_list():
    crops = select_callouts(["not a dict", None, _region("r1", "Ø", (0, 0, 40, 20))], **PAGE)
    assert [c.region_id for c in crops] == ["r1"]


def test_the_page_number_travels_with_the_crop():
    crops = select_callouts([_region("r1", "Ø", (0, 0, 40, 20), page=3)], **PAGE)
    assert crops[0].page == 3


def test_a_corrupted_read_that_still_parses_is_only_caught_by_confidence():
    """The finding that inverts the two reasons, pinned so it is not re-discovered.

    "12D mm" (was Ø120) parses to linear 12.0. A confidently reported WRONG number is
    the dangerous failure, not an unreadable one, because a number is exactly what
    every downstream check was expecting.

    This used to read "1 2D mm" -> linear 1.0 + linear 2.0. That string no longer
    parses at all: `merge.MIN_BARE_LINEAR_MM` (2026-09-05) floors bare numbers below
    3 mm, because a bare `1` was being bound as a part extent on normaldrawing_2. The
    fixture moved rather than the floor, and it moved to a STRONGER case — 12.0 is a
    plausible dimension, so nothing downstream can reject it on magnitude either.
    """
    assert parse_ocr_dimensions("12D mm"), "the premise: this corruption parses"

    unscored = _region("r1", "12D mm", (0, 0, 40, 20))
    assert select_callouts([unscored], **PAGE) == [], "nothing marks this as suspect"

    scored = _region("r1", "12D mm", (0, 0, 40, 20), conf=0.35)
    crops = select_callouts([scored], **PAGE)
    assert [c.reason for c in crops] == ["low_confidence"]


# ── reading, fail-soft per crop ─────────────────────────────────────────────

def _crop(rid="r1", reason="unparsed", text="Ø"):
    return CalloutCrop(region_id=rid, page=1, box=(0, 0, 50, 30), text=text,
                       confidence=None, reason=reason)


def test_one_failing_crop_never_costs_the_page_the_others():
    def reader(crop):
        if crop.region_id == "boom":
            raise TimeoutError("sidecar")
        return "Ø10"

    reads = read_callouts([_crop("boom"), _crop("ok")], reader)
    assert [r.crop.region_id for r in reads] == ["ok"]


def test_a_crop_that_reads_nothing_useful_is_dropped_not_recorded_empty():
    """'We could not ask' and 'there was nothing there' are different facts."""
    assert read_callouts([_crop()], lambda _c: "") == []
    assert read_callouts([_crop()], lambda _c: "図面") == []


# ── the merge: additive, and disagreement is surfaced ───────────────────────

def _read(text, reason="unparsed", rid="r1"):
    return CalloutRead(
        crop=_crop(rid, reason), text=text, dimensions=tuple(parse_ocr_dimensions(text))
    )


def test_a_dimension_only_the_crop_could_read_is_added():
    page = parse_ocr_dimensions("120mm")
    merged, notes = merge_callout_reads(page, [_read("Ø10")])
    assert any(d.kind == "diameter" and d.value == 10 for d in merged)
    assert notes == []


def test_a_crop_never_overwrites_a_dimension_the_page_already_had():
    """A silent replacement is a number changing under the operator with no record."""
    page = parse_ocr_dimensions("Ø10")
    merged, _notes = merge_callout_reads(page, [_read("Ø10")])
    assert len([d for d in merged if d.kind == "diameter"]) == 1


def test_a_disagreeing_crop_re_read_is_surfaced_rather_than_resolved():
    page = parse_ocr_dimensions("Ø20")
    merged, notes = merge_callout_reads(page, [_read("Ø10", reason="low_confidence")])
    assert {d.value for d in merged if d.kind == "diameter"} == {20, 10}
    assert notes and "crop re-read" in notes[0]


def test_the_merge_of_nothing_changes_nothing():
    page = parse_ocr_dimensions("120mm")
    merged, notes = merge_callout_reads(page, [])
    assert merged == page and notes == []


# ── the wired entry point ───────────────────────────────────────────────────

def test_without_a_reader_the_lane_is_byte_identical_to_today():
    """An OCR outage must not become a parse failure."""
    regions = [_region("r1", "1 2D", (0, 0, 40, 20))]
    got, notes = parse_dimensions_with_callout_reread("120mm", regions, **PAGE)
    assert notes == []
    from engineering_parser.dimensions import parse_dimensions_from_ocr
    assert got == parse_dimensions_from_ocr("120mm", regions)


def test_a_crop_read_reaches_the_parsed_dimensions_with_its_own_bbox():
    regions = [_region("r1", "Ø", (100, 200, 140, 220))]
    got, _notes = parse_dimensions_with_callout_reread(
        "120mm", regions, reader=lambda _c: "Ø10", **PAGE
    )
    found = [d for d in got if d.kind == "diameter" and d.value == 10]
    assert len(found) == 1
    assert found[0].region_id == "r1"
    # region (100,200)-(140,220) padded by 25% of each side, floor 4px
    assert found[0].bbox == [90.0, 195.0, 151.0, 226.0], "the CROP rectangle, in page pixels"


def test_no_regions_means_no_crops_and_no_reader_calls():
    calls = []
    got, notes = parse_dimensions_with_callout_reread(
        "120mm", [], reader=lambda c: calls.append(c) or "Ø10", **PAGE
    )
    assert calls == [] and notes == []
    assert [d.value for d in got] == [120]
