"""CADIMPROVEMENTPLAN20260828 §3.2 — reading a drawing at more than one orientation.

Rotated dimension callouts read at 14 % (7/50) on the real crop val set. A drawing
dimensions its vertical extents with vertical text, so this is not a tail case; it is
half of every sheet, and a detector trained on horizontal textlines does not find it.

The recall lift belongs to the box the code runs on. What is testable HERE, and what
actually decides whether the lift is usable, is the coordinate mapping: a callout found
in a rotated pass has to come back onto the same source rectangle it occupies upright.
The bbox is the citation primitive — a read whose rectangle is off by a rotation is
worse than a read that never happened — so every case below is about geometry, and the
round-trip is asserted against known rectangles rather than against itself.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import PIL.Image
import pytest

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"ocr_{name}", _OCR_SERVER_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ori = _load("orientation")


# ── the spec parser: total, and never rounds ────────────────────────────────

def test_upright_is_always_read_and_read_first():
    assert ori.parse_orientations("90,270")[0] == 0
    assert ori.parse_orientations("") == (0,)
    assert ori.parse_orientations("0,90,270") == (0, 90, 270)


def test_duplicates_collapse_and_order_is_preserved():
    assert ori.parse_orientations("270,90,270,0") == (0, 270, 90)


def test_a_non_quarter_turn_is_dropped_not_rounded():
    """A 45 that silently became 90 would be a lie about what was read."""
    assert ori.parse_orientations("45,90") == (0, 90)


def test_a_hostile_spec_degrades_to_upright_rather_than_failing():
    """A bad env var must not take OCR down for every consumer of this server."""
    assert ori.parse_orientations("; ,,abc, 12.5,") == (0,)


def test_angles_are_normalised_modulo_360():
    assert ori.parse_orientations("450") == (0, 90)


# ── the mapping, against known rectangles ───────────────────────────────────

@pytest.mark.parametrize("degrees", [0, 90, 180, 270])
def test_a_point_survives_rotation_and_unrotation(degrees):
    """Forward through PIL, back through our arithmetic — the same pixel."""
    width, height = 40, 24
    image = PIL.Image.new("RGB", (width, height), "white")
    image.putpixel((7, 3), (255, 0, 0))

    turned = ori.rotate_ccw(image, degrees)
    found = [
        (x, y)
        for y in range(turned.height)
        for x in range(turned.width)
        if turned.getpixel((x, y)) == (255, 0, 0)
    ]
    assert len(found) == 1, "a quarter turn is a permutation, not a resample"

    back = ori.unrotate_point(*found[0], degrees, width=width, height=height)
    assert back == (7, 3)


def test_rotation_swaps_the_page_dimensions():
    image = PIL.Image.new("RGB", (40, 24))
    assert ori.rotate_ccw(image, 90).size == (24, 40)
    assert ori.rotate_ccw(image, 180).size == (40, 24)
    assert ori.rotate_ccw(image, 0) is image


def test_a_non_quarter_turn_is_refused_rather_than_resampled():
    with pytest.raises(ValueError):
        ori.rotate_ccw(PIL.Image.new("RGB", (4, 4)), 45)
    with pytest.raises(ValueError):
        ori.unrotate_point(0, 0, 45, width=4, height=4)


def test_bbox_is_recomputed_from_the_mapped_polygon():
    """A rotated quad's corner ORDER changes; rotating the rectangle instead would
    give a box with negative width a quarter of the time."""
    items = [{
        "text": "Ø10",
        "polygon": [[10.0, 5.0], [30.0, 5.0], [30.0, 15.0], [10.0, 15.0]],
        "bbox": [10.0, 5.0, 30.0, 15.0],
        "confidence": 0.9,
    }]
    mapped = ori.unrotate_items(items, 90, width=100, height=50)
    x0, y0, x1, y1 = mapped[0]["bbox"]
    assert x1 > x0 and y1 > y0, "a bbox must never come back inside out"
    # 90° CCW: the horizontal callout occupies a VERTICAL strip of the source page
    assert (x1 - x0) < (y1 - y0)


def test_items_without_a_polygon_still_map_by_bbox():
    items = [{"text": "12", "bbox": [10.0, 5.0, 30.0, 15.0], "confidence": 0.8}]
    mapped = ori.unrotate_items(items, 180, width=100, height=50)
    assert mapped[0]["bbox"] == [69.0, 34.0, 89.0, 44.0]


def test_an_upright_pass_is_left_completely_alone():
    items = [{"text": "12", "bbox": [1.0, 2.0, 3.0, 4.0], "polygon": [[1.0, 2.0]]}]
    assert ori.unrotate_items(items, 0, width=10, height=10) == items


def test_a_mapped_bbox_stays_on_the_page():
    """Off-page coordinates are the signature of using the ROTATED size here."""
    width, height = 120, 80
    items = [{
        "text": "40",
        "polygon": [[0.0, 0.0], [79.0, 0.0], [79.0, 119.0], [0.0, 119.0]],
        "bbox": [0.0, 0.0, 79.0, 119.0],
    }]
    x0, y0, x1, y1 = ori.unrotate_items(items, 90, width=width, height=height)[0]["bbox"]
    assert 0 <= x0 <= x1 <= width - 1
    assert 0 <= y0 <= y1 <= height - 1


# ── the merge: one callout, not two ─────────────────────────────────────────

def _item(text, bbox, conf):
    return {"text": text, "bbox": list(bbox), "confidence": conf}


def test_a_callout_only_the_rotated_pass_found_is_kept():
    """The entire point of the sweep."""
    merged = ori.merge_orientation_reads([
        [_item("120", (0, 0, 50, 10), 0.9)],
        [_item("40", (200, 0, 210, 60), 0.8)],
    ])
    assert {i["text"] for i in merged} == {"120", "40"}


def test_the_same_callout_seen_twice_collapses_to_the_better_read():
    merged = ori.merge_orientation_reads([
        [_item("12O", (0, 0, 50, 10), 0.42)],
        [_item("120", (1, 0, 51, 10), 0.95)],
    ])
    assert len(merged) == 1
    assert merged[0]["text"] == "120"


def test_a_tie_keeps_the_upright_read():
    """Deterministic, so an eval cannot reorder under an equal-confidence coin flip."""
    merged = ori.merge_orientation_reads([
        [_item("upright", (0, 0, 50, 10), 0.7)],
        [_item("rotated", (0, 0, 50, 10), 0.7)],
    ])
    assert merged[0]["text"] == "upright"


def test_barely_overlapping_reads_are_two_callouts():
    merged = ori.merge_orientation_reads([
        [_item("120", (0, 0, 50, 10), 0.9)],
        [_item("40", (45, 0, 95, 10), 0.9)],
    ])
    assert len(merged) == 2


def test_items_without_a_bbox_are_carried_rather_than_dropped():
    merged = ori.merge_orientation_reads([[{"text": "no box", "confidence": 0.5}]])
    assert merged == [{"text": "no box", "confidence": 0.5}]


def test_a_missing_confidence_never_beats_a_real_one():
    merged = ori.merge_orientation_reads([
        [_item("120", (0, 0, 50, 10), 0.6)],
        [{"text": "junk", "bbox": [0, 0, 50, 10]}],
    ])
    assert len(merged) == 1 and merged[0]["text"] == "120"
