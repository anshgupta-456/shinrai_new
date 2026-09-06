"""ink_dimensions — a dimension line is a thin line with an extension line at each end.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from engineering_parser import ink_dimensions, ink_faces  # noqa: E402
from factory_kernel.dimension_binding import (  # noqa: E402
    PositionedLinear,
    Span,
    bind_plate_extent,
    bind_spans,
    estimate_scale,
)

THICK, THIN = 4, 1
W, H = 1200, 800


def _dimensioned_sheet(tmp_path: Path, *, with_height=True) -> Path:
    """A 300 x 400 px part (thick), JIS-style dimension lines (thin) with extension
    lines: the width below, the height to the left, a feature dimension inside, plus a
    centre line pair, a leader, hatching and text — none of which are dimension lines."""
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)
    # width: extension lines down from the outline, dimension line between them
    cv2.line(page, (300, 610), (300, 660), 0, THIN)
    cv2.line(page, (600, 610), (600, 660), 0, THIN)
    cv2.line(page, (300, 640), (600, 640), 0, THIN)
    if with_height:
        cv2.line(page, (290, 200), (240, 200), 0, THIN)
        cv2.line(page, (290, 600), (240, 600), 0, THIN)
        cv2.line(page, (250, 200), (250, 600), 0, THIN)
    # a feature dimension inside the part: 150 px between two thin extension lines
    cv2.line(page, (350, 380), (350, 420), 0, THIN)
    cv2.line(page, (500, 380), (500, 420), 0, THIN)
    cv2.line(page, (350, 400), (500, 400), 0, THIN)
    # distractors
    cv2.line(page, (450, 150), (450, 650), 0, THIN)   # centre line (no perpendicular at its ends)
    cv2.line(page, (600, 300), (760, 260), 0, THIN)   # leader, one end free
    for y in range(230, 300, 10):                     # hatching, diagonal
        cv2.line(page, (320, y), (360, y - 30), 0, THIN)
    for x in (420, 436, 452):                         # text blobs
        cv2.rectangle(page, (x, 618), (x + 8, 632), 0, THIN)
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def test_only_lines_with_extension_lines_at_both_ends_are_dimensions(tmp_path):
    lines, notes = ink_dimensions.detect_dimension_lines(_dimensioned_sheet(tmp_path), dpi=200)
    by_axis = sorted((l.axis, round(l.span_px)) for l in lines)
    assert by_axis == [("x", 150), ("x", 300), ("y", 400)], (by_axis, notes)
    width = next(l for l in lines if l.axis == "x" and round(l.span_px) == 300)
    assert abs(width.start[0] * W - 300) <= 3 and abs(width.end[0] * W - 600) <= 3
    assert abs(width.pos * H - 640) <= 2


def test_thick_outline_edges_are_never_dimension_lines(tmp_path):
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)   # thick edges meet at corners
    out = tmp_path / "plain.png"
    cv2.imwrite(str(out), page)
    lines, _ = ink_dimensions.detect_dimension_lines(out, dpi=200)
    assert lines == []


def test_missing_and_unreadable_pages_are_notes(tmp_path):
    assert ink_dimensions.detect_dimension_lines(tmp_path / "nope.png")[1] == ["no_image"]
    bogus = tmp_path / "x.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    assert ink_dimensions.detect_dimension_lines(bogus)[0] == []


def _lin(value, x0, y0, x1, y1, rid):
    return PositionedLinear(value=value, bbox=(x0 / W, y0 / H, x1 / W, y1 / H), region_id=rid)


def test_spans_bind_the_number_written_on_them_and_yield_a_scale(tmp_path):
    page = _dimensioned_sheet(tmp_path)
    lines, _ = ink_dimensions.detect_dimension_lines(page, dpi=200)
    spans = [Span(l.axis, l.start, l.end, l.span_px) for l in lines]
    linears = [
        _lin(495.0, 430, 618, 470, 632, "w"),    # on the width line
        _lin(660.0, 225, 380, 245, 420, "h"),    # on the height line (rotated text)
        _lin(60.0, 410, 385, 440, 398, "in"),    # on the inside line — but 150 px is not 60 mm at this scale
        _lin(991.0, 1000, 700, 1060, 730, "tbl"),  # nowhere near a line
    ]
    bound = bind_spans(spans, linears)
    assert {b.region_id: round(b.span.span_px) for b in bound} == {"w": 300, "h": 400, "in": 150}
    scale = estimate_scale(bound)
    assert scale is not None
    assert abs(scale.px_per_mm - 300 / 495) < 0.01 and scale.support == 2
    assert scale.outliers == ("in",), "the inside number does not match its span"

    face, _ = ink_faces.part_face(page, dpi=200)
    assert face is not None
    binding = bind_plate_extent(face.bbox, linears, spans=spans, outline_px=face.centerline_px_extent)
    assert binding.width is not None and binding.width.value == 495.0 and binding.width.source == "ink_span"
    assert binding.height is not None and binding.height.value == 660.0 and binding.height.source == "ink_span"
    assert binding.scale is not None and binding.scale.support == 2


def test_one_bound_span_measures_the_other_axis(tmp_path):
    page = _dimensioned_sheet(tmp_path, with_height=False)
    lines, _ = ink_dimensions.detect_dimension_lines(page, dpi=200)
    spans = [Span(l.axis, l.start, l.end, l.span_px) for l in lines]
    linears = [_lin(495.0, 430, 618, 470, 632, "w")]
    face, _ = ink_faces.part_face(page, dpi=200)
    binding = bind_plate_extent(face.bbox, linears, spans=spans, outline_px=face.centerline_px_extent)
    assert binding.width is not None and binding.width.source == "ink_span"
    assert binding.height is not None and binding.height.source == "cv" and binding.height.side == "measured"
    # 400 px between the outline's centrelines at 300 px / 495 mm → 660 mm
    assert abs(binding.height.value - 660.0) < 3, (binding.height, face.stroke_px)
    assert "height_measured_from_scale" in binding.notes


def test_a_span_names_its_axis_regardless_of_magnitude(tmp_path):
    """The 991 trap, inverted: a SMALLER number on the outline's own dimension line
    beats a larger one merely sitting in the band."""
    page = _dimensioned_sheet(tmp_path, with_height=False)
    lines, _ = ink_dimensions.detect_dimension_lines(page, dpi=200)
    spans = [Span(l.axis, l.start, l.end, l.span_px) for l in lines]
    linears = [
        _lin(495.0, 430, 618, 470, 632, "w"),
        _lin(991.0, 430, 690, 470, 704, "big"),  # in the band below, on no line
    ]
    face, _ = ink_faces.part_face(page, dpi=200)
    binding = bind_plate_extent(face.bbox, linears, spans=spans)
    assert binding.width is not None and binding.width.value == 495.0 and binding.width.source == "ink_span"
    assert any(n.startswith("spans_bound=") for n in binding.notes)


def test_pipeline_a_reports_the_span_binding(tmp_path, monkeypatch):
    import asyncio

    import pipeline_a

    page = _dimensioned_sheet(tmp_path)
    regions = [
        {"id": "w", "page": 1, "bbox": [430, 618, 470, 632], "text": "495 mm"},
        {"id": "h", "page": 1, "bbox": [225, 380, 245, 420], "text": "660 mm"},
        {"id": "tbl", "page": 1, "bbox": [1000, 700, 1060, 730], "text": "991 mm"},
    ]
    res = asyncio.run(pipeline_a.run_pipeline_a(
        page, ocr_text="PLATE 495 mm 660 mm 991 mm", payload={"regions": regions, "metadata": {}},
        vision_images=[page],
    ))
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0)
    srcs = {d.id: d.source for d in ir.dimensions if d.id in ("d_w", "d_h")}
    assert srcs == {"d_w": "ink_span", "d_h": "ink_span"}
    binding = (ir.metadata or {}).get("extent_binding") or {}
    assert binding.get("scale", {}).get("support") == 2


# ── a fax has no thin ink, and the lane must not go blind on it ──────────────
#
# Measured 2026-09-06 on the customer pairs: normaldrawing_1's thin mask is 0.00 % of the
# page and complex_drawing_1's is 0.19 %, because `thick_ink` classes a fax's every stroke
# as thick. This lane was handed an empty image and correctly found nothing in it — on
# three of five sheets. Pages with a span on BOTH axes went 1/5 -> 5/5.

def _fax_sheet(tmp_path: Path) -> Path:
    """The same drawing as `_dimensioned_sheet`, drawn at ONE weight — a fax."""
    page = np.full((H, W), 255, dtype=np.uint8)
    weight = THICK  # everything heavy: no hierarchy for the weight filter to find
    cv2.rectangle(page, (300, 200), (600, 600), 0, weight)
    cv2.line(page, (300, 610), (300, 660), 0, weight)
    cv2.line(page, (600, 610), (600, 660), 0, weight)
    cv2.line(page, (300, 640), (600, 640), 0, weight)
    cv2.line(page, (290, 200), (240, 200), 0, weight)
    cv2.line(page, (290, 600), (240, 600), 0, weight)
    cv2.line(page, (250, 200), (250, 600), 0, weight)
    out = tmp_path / "fax.png"
    cv2.imwrite(str(out), page)
    return out


def test_a_one_weight_sheet_still_yields_its_dimension_lines(tmp_path):
    lines, notes = ink_dimensions.detect_dimension_lines(_fax_sheet(tmp_path), dpi=200)
    assert lines, notes
    assert "full_ink_fallback" in notes, notes
    axes = {l.axis for l in lines}
    assert axes == {"x", "y"}, (axes, notes)


def test_the_fallback_still_refuses_the_part_edges(tmp_path):
    """The guard above, under the fallback: on a one-weight sheet the outline and the
    dimension lines are the same weight, so CROSSING is what separates them. A part's
    corner terminates; an extension line runs past."""
    lines, _ = ink_dimensions.detect_dimension_lines(_fax_sheet(tmp_path), dpi=200)
    spans = sorted(round(l.span_px) for l in lines)
    # Exactly two: the width and the height. The outline's own edges measure the same
    # distances and must not appear as lines of their own. The few pixels of slack are
    # the stroke's own width — at this weight a run's box is wider than its centreline,
    # which is why the thin fixture above can assert exact spans and this one cannot.
    assert len(spans) == 2, spans
    assert abs(spans[0] - 300) <= 6 and abs(spans[1] - 400) <= 6, spans


def test_the_fallback_only_runs_when_the_thin_pass_came_up_short(tmp_path):
    """A drawing whose weights DO separate is untouched — no fallback, same answer."""
    lines, notes = ink_dimensions.detect_dimension_lines(_dimensioned_sheet(tmp_path), dpi=200)
    assert "full_ink_fallback" not in notes, notes
    assert sorted((l.axis, round(l.span_px)) for l in lines) == [
        ("x", 150), ("x", 300), ("y", 400)
    ]


def test_a_page_of_nothing_but_a_rectangle_still_yields_nothing(tmp_path):
    """`test_thick_outline_edges_are_never_dimension_lines` under the fallback: the
    fallback runs (the thin pass found none) and must still come back empty."""
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)
    out = tmp_path / "plain2.png"
    cv2.imwrite(str(out), page)
    lines, notes = ink_dimensions.detect_dimension_lines(out, dpi=200)
    assert lines == [], notes
