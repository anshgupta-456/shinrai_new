"""The part is the shape that matches the sheet, in either orientation -- not the frame.

MEASURED 2026-09-12 on 590-260625-9253-MH, a fax. Its ruled frame is inset (a fax
header sits above it), so neither the both-axis span rule nor the edge-hugging rule
caught it, and the contour lane already ranked candidates by aspect rather than size --
but the AREA FLOOR that keeps a lucky blob from beating the part was taken from the
largest candidate of all. The frame set the floor; the 40 x 50 plate, at 0.039 of the
page and 0.801 against a stated 0.800, fell under it; the frame was modelled.

And the stated aspect came from a doc-lane label written the wrong way round (50 x 40),
so the plate at 0.80 was rejected against an expected 1.25 while a cluster at 0.98
passed. The sheet states two numbers; which is the width is exactly what is in
question, and the drawing may not be filtered by the label's guess.

A second family: on the same fax the relaxed Hough ladder shipped nine "holes" of 2 to
8 mm into a plate whose only feature is a slot -- `cv_raw_circle_count=0`, no hole
callout anywhere, six ink stations on one axis and none on the other.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser import geometry_cv as G  # noqa: E402

W, H = 1600, 2200


def _fax(tmp: Path) -> Path:
    """An inset ruled frame, a portrait plate inside it, and some text-sized ink."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (140, 380), (1460, 1900), 0, 4)          # the frame, inset
    cv2.rectangle(img, (700, 1050), (1100, 1550), 0, 3)         # the plate: 400 x 500
    for y in (120, 200, 280):                                    # header lines
        cv2.putText(img, "FAX 26-06-25 09:57", (160, y), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)
    cv2.putText(img, "HOT 5t", (720, 900), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 0, 3)
    out = tmp / "fax.png"
    cv2.imwrite(str(out), img)
    return out


def _bbox(o) -> tuple[int, int, int, int]:
    return tuple(int(round(v)) for v in o.px_bbox)


def test_the_plate_beats_the_frame_when_the_label_is_right(tmp_path: Path) -> None:
    o, _rej, notes = G.detect_part_outline(_fax(tmp_path), expect_aspect=400 / 500)
    assert o is not None, notes
    x0, y0, x1, y1 = _bbox(o)
    assert abs(x0 - 700) < 8 and abs(y0 - 1050) < 8 and abs(x1 - 1100) < 8 and abs(y1 - 1550) < 8, _bbox(o)


def test_the_plate_beats_the_frame_when_the_label_is_swapped(tmp_path: Path) -> None:
    """Expecting 500/400 must still find the part drawn at 400/500."""
    o, _rej, notes = G.detect_part_outline(_fax(tmp_path), expect_aspect=500 / 400)
    assert o is not None, notes
    x0, y0, x1, y1 = _bbox(o)
    assert abs(x0 - 700) < 8 and abs(y1 - 1550) < 8, _bbox(o)
    assert (x1 - x0) / (y1 - y0) == pytest.approx(0.8, abs=0.03)


def test_either_orientation_is_the_same_two_numbers() -> None:
    assert G._aspect_ratio_either(400, 500, 0.8) == pytest.approx(1.0)
    assert G._aspect_ratio_either(400, 500, 1.25) == pytest.approx(1.0)
    assert G._aspect_ratio_either(400, 500, 0.92) == pytest.approx(0.8 / 0.92)
    assert G._aspect_ratio_either(400, 0, 0.8) == 0.0


def test_the_floor_is_set_by_what_agrees() -> None:
    src = inspect.getsource(G.detect_part_outline)
    assert "EXPECT_ASPECT_TIGHT" in src
    assert "max(area for _e, area, _o in agreeing)" in src


# ── no phantom holes on a sheet that states none ───────────────────────────────────

def test_one_axis_is_not_a_voucher_on_a_dense_level() -> None:
    six_x_no_y = ([10.0, 20.0, 30.0, 40.0, 50.0, 60.0], [])
    by, *_ = G._corroborate(20.3, 15.0, 3.0, None, None, six_x_no_y, require_both_axes=True)
    assert by == ""
    by, *_ = G._corroborate(20.3, 15.0, 3.0, None, None, six_x_no_y)
    assert by == "ink_station", "the sparse-level behaviour is unchanged"


def test_two_axes_still_vouch_on_a_dense_level() -> None:
    both = ([10.0, 20.0], [15.0, 45.0])
    by, cx, cy, _d = G._corroborate(20.3, 14.8, 3.0, None, None, both, require_both_axes=True)
    assert by == "ink_station" and (cx, cy) == (20.0, 15.0)


def test_the_ladder_only_searches_for_stated_holes() -> None:
    """Relaxing the detector is justified by a callout the strict levels missed. With
    no φ, no `n-` and no chain there is nothing to look for, and what accumulator 30
    finds on a fax is arrowheads."""
    src = inspect.getsource(G._relax_on_crop)
    assert "cv_relax_skipped:no_stated_holes" in src
    guard = src.index("cv_relax_skipped:no_stated_holes")
    assert guard < src.index("CIRCLE_RELAX_LADDER"), "the guard sits before the ladder runs"


def test_the_inverse_is_admitted_only_when_it_fits_tightly() -> None:
    """A swapped label is still an exact statement: the drawing matches its inverse
    closely or not at all. BIN's hand sketch is not to scale (drawn 0.80 for a stated
    80 x 150), and at the loose band a header stamp box at 1.64 was admitted through
    the inverse 1.875 and modelled as the plate."""
    assert G._aspect_ratio_either(297, 181, 80 / 150) == pytest.approx((297 / 181) / (80 / 150))
    assert G._aspect_ratio_either(400, 500, 1.25) == pytest.approx(1.0)


def test_a_sketch_that_matches_neither_way_yields_no_outline(tmp_path: Path) -> None:
    """Then the CV lane says so, as it did before, instead of adopting a stamp."""
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (600, 100), (900, 280), 0, 3)           # a header box, 1.66
    cv2.rectangle(img, (500, 1000), (1100, 1750), 0, 3)        # a plate drawn at 0.80
    out = tmp_path / "sketch.png"
    cv2.imwrite(str(out), img)
    o, _rej, notes = G.detect_part_outline(out, expect_aspect=80 / 150)
    assert o is None or (o.px_bbox[1] > 900), (notes, getattr(o, "px_bbox", None))
