"""CADIMPROVEMENTPLAN20260828 §5.1/§5.2 — finding the views before reading in them.

A drawing is three or four pictures and a title block sharing a page. Reading the whole
sheet at once spends the model's resolution on white space and invites the confusion
that produces the wrong part — a diameter from the side view attached to the outline of
the front view.

The clustering geometry is what decides whether a leader line joins its view or floats
off as a "view" of its own, so it is tested against known rectangles rather than left to
whatever the contour finder happened to return on one fixture.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from engineering_parser.view_segment import (
    box_area,
    boxes_touch,
    cluster_boxes,
    crop_box_pixels,
    drop_frame_and_noise,
    drop_overlapping,
    label_views,
    segment_views,
)


# ── clustering ──────────────────────────────────────────────────────────────

def test_strokes_of_one_view_join_into_one_box():
    boxes = [(0.1, 0.1, 0.2, 0.2), (0.21, 0.1, 0.3, 0.2)]
    assert cluster_boxes(boxes, gap=0.02) == [(0.1, 0.1, 0.3, 0.2)]


def test_two_views_apart_stay_two_views():
    boxes = [(0.05, 0.1, 0.25, 0.4), (0.6, 0.1, 0.8, 0.4)]
    assert len(cluster_boxes(boxes, gap=0.02)) == 2


def test_clustering_runs_to_a_fixed_point():
    """Merging A with B can bring the union within reach of C; a single pass would
    split a view in two depending only on contour order."""
    boxes = [(0.0, 0.0, 0.1, 0.1), (0.3, 0.0, 0.4, 0.1), (0.15, 0.0, 0.25, 0.1)]
    assert cluster_boxes(boxes, gap=0.06) == [(0.0, 0.0, 0.4, 0.1)]


def test_clustering_is_order_independent():
    boxes = [(0.0, 0.0, 0.1, 0.1), (0.3, 0.0, 0.4, 0.1), (0.15, 0.0, 0.25, 0.1)]
    assert cluster_boxes(boxes, gap=0.06) == cluster_boxes(list(reversed(boxes)), gap=0.06)


def test_touching_is_symmetric_and_includes_overlap():
    a, b = (0.0, 0.0, 0.2, 0.2), (0.19, 0.19, 0.4, 0.4)
    assert boxes_touch(a, b, 0.0) and boxes_touch(b, a, 0.0)


# ── rejecting what is not a view ────────────────────────────────────────────

def test_the_page_frame_is_not_a_view():
    boxes = [(0.0, 0.0, 1.0, 1.0), (0.1, 0.1, 0.4, 0.4)]
    assert drop_frame_and_noise(boxes) == [(0.1, 0.1, 0.4, 0.4)]


def test_a_dimension_rail_is_not_a_view():
    boxes = [(0.1, 0.1, 0.4, 0.4), (0.5, 0.5, 0.505, 0.51)]
    assert drop_frame_and_noise(boxes) == [(0.1, 0.1, 0.4, 0.4)]


def test_the_title_block_is_excluded_by_region():
    title = (0.6, 0.75, 1.0, 1.0)
    boxes = [(0.1, 0.1, 0.4, 0.4), (0.65, 0.8, 0.95, 0.95)]
    assert drop_overlapping(boxes, [title]) == [(0.1, 0.1, 0.4, 0.4)]


def test_a_view_that_merely_grazes_the_title_block_survives():
    """Excluding by majority overlap, not by touching — a leader that reaches the
    title block must not delete the view it belongs to."""
    title = (0.6, 0.75, 1.0, 1.0)
    box = (0.1, 0.1, 0.7, 0.8)
    assert drop_overlapping([box], [title]) == [box]


# ── roles, without claiming a projection convention ─────────────────────────

def test_the_largest_view_is_the_primary():
    regions = label_views([(0.5, 0.1, 0.7, 0.3), (0.05, 0.05, 0.45, 0.45)])
    assert regions[0].role == "primary"
    assert regions[0].bbox == (0.05, 0.05, 0.45, 0.45)


def test_a_view_sharing_the_primary_rows_carries_depth_along_x():
    regions = label_views([(0.05, 0.05, 0.45, 0.45), (0.55, 0.1, 0.75, 0.4)])
    assert [r.role for r in regions] == ["primary", "horizontal"]


def test_a_view_sharing_the_primary_columns_carries_depth_along_y():
    regions = label_views([(0.05, 0.05, 0.45, 0.45), (0.1, 0.55, 0.4, 0.75)])
    assert [r.role for r in regions] == ["primary", "vertical"]


def test_a_view_aligned_with_neither_is_carried_as_detached():
    regions = label_views([(0.05, 0.05, 0.35, 0.35), (0.6, 0.6, 0.8, 0.8)])
    assert regions[1].role == "detached"


def test_the_ir_view_never_claims_top_or_side():
    """First-angle and third-angle put them on OPPOSITE sides and the sheet does not
    always say which is in use. Position is recorded; the convention is not guessed."""
    regions = label_views([(0.05, 0.05, 0.45, 0.45), (0.1, 0.55, 0.4, 0.75)])
    kinds = [r.as_source_view()["kind"] for r in regions]
    assert kinds == ["front", "unknown"]


def test_the_source_view_shape_matches_the_ir():
    from factory_kernel.ir import SourceView

    view = label_views([(0.1, 0.2, 0.3, 0.4)])[0].as_source_view(page=2)
    parsed = SourceView.model_validate(view)
    assert parsed.page == 2 and parsed.bbox == [0.1, 0.2, 0.3, 0.4]


def test_no_views_is_an_empty_list_not_a_crash():
    assert label_views([]) == []


# ── cropping ────────────────────────────────────────────────────────────────

def test_a_crop_is_padded_and_clamped_to_the_page():
    x0, y0, x1, y1 = crop_box_pixels((0.0, 0.0, 0.5, 0.5), 1000, 800)
    assert (x0, y0) == (0, 0)
    assert x1 > 500 and y1 > 400


def test_a_degenerate_view_box_falls_back_to_the_whole_page():
    """A page whose views cannot be separated is a page to read whole, not a job to
    fail."""
    assert crop_box_pixels((0.5, 0.5, 0.5, 0.5), 100, 80, pad=0.0) == (0, 0, 100, 80)


# ── the CV pass degrades rather than raising ────────────────────────────────

def test_a_missing_image_is_a_note_not_an_exception():
    regions, notes = segment_views(Path("does-not-exist.png"))
    assert regions == []
    assert notes and notes[0] in ("no_image", "view_segment_disabled")


def test_a_real_two_view_sheet_is_separated(tmp_path):
    """A synthetic sheet: a big rectangle on the left, a narrow one to its right,
    sharing rows — the shape of a front view plus its side view."""
    import pytest

    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    page = numpy.full((800, 1200), 255, dtype=numpy.uint8)
    cv2.rectangle(page, (100, 200), (500, 600), 0, 3)
    cv2.rectangle(page, (800, 250), (950, 550), 0, 3)
    path = tmp_path / "sheet.png"
    cv2.imwrite(str(path), page)

    regions, notes = segment_views(path)
    assert len(regions) == 2, notes
    assert regions[0].role == "primary"
    assert regions[1].role == "horizontal", "the side view shares the primary's rows"


# ── §5.4 section hatching ───────────────────────────────────────────────────

def test_a_hatch_bundle_is_found_modulo_180_degrees():
    """A hatch line has no direction; letting 44 and 224 fall in different bundles
    would halve every count."""
    from engineering_parser.view_segment import dominant_angle

    angle, members = dominant_angle([44.0, 45.0, 46.0, 224.0, 90.0])
    assert len(members) == 4
    assert 43.0 <= angle <= 47.0


def test_evenly_spaced_parallel_lines_are_hatching():
    from engineering_parser.view_segment import looks_like_hatching

    hatched, spacing = looks_like_hatching([0, 5, 10, 15, 20, 25])
    assert hatched and spacing == 5


def test_a_stack_of_shaft_steps_is_not_hatching():
    """The false positive that matters: parallel GEOMETRY lines are spaced by the
    part, and marking a stepped shaft as a section sends its depths to the wrong
    reader."""
    from engineering_parser.view_segment import looks_like_hatching

    hatched, _spacing = looks_like_hatching([0, 5, 40, 45, 80, 120])
    assert not hatched


def test_too_few_lines_is_never_hatching():
    from engineering_parser.view_segment import looks_like_hatching

    assert looks_like_hatching([0, 5, 10]) == (False, 0.0)


def test_hatch_detection_degrades_without_an_image():
    from engineering_parser.view_segment import detect_hatching

    result = detect_hatching(None)
    assert result.is_section is False
    assert "no_image" in result.notes or any("cv_unavailable" in n for n in result.notes)


def test_a_real_hatched_region_is_detected(tmp_path):
    import pytest

    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    page = numpy.full((400, 400), 255, dtype=numpy.uint8)
    for offset in range(-400, 400, 14):          # 45° hatch at a fixed pitch
        cv2.line(page, (offset, 0), (offset + 400, 400), 0, 1)
    path = tmp_path / "section.png"
    cv2.imwrite(str(path), page)

    result = detect_hatching_of(path)
    assert result.is_section, result.notes
    assert 35 <= result.angle_deg <= 55


def test_a_plain_outline_is_not_a_section(tmp_path):
    import pytest

    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    page = numpy.full((400, 400), 255, dtype=numpy.uint8)
    cv2.rectangle(page, (60, 60), (340, 340), 0, 3)
    path = tmp_path / "outline.png"
    cv2.imwrite(str(path), page)

    assert detect_hatching_of(path).is_section is False


def detect_hatching_of(path):
    from engineering_parser.view_segment import detect_hatching

    return detect_hatching(path)
