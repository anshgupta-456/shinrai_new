"""dimension_binding — the extent comes from the band the extent is written in.

The fixture is the 2026-09-04 failure in miniature: a 495 x 660 outline, its width above,
its height beside it, a feature dimension inside it, and 991 / 911 elsewhere on the sheet
where "the two largest linears" found them.
"""
from __future__ import annotations

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.dimension_binding import (
    PositionedLinear,
    bind_plate_extent,
    positioned_linears,
)
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.resolve import _EVIDENCE_RANK

OUTLINE = (0.20, 0.20, 0.70, 0.80)


def _lin(value, x0, y0, x1, y1, rid=None):
    return PositionedLinear(value=value, bbox=(x0, y0, x1, y1), region_id=rid)


SHEET = [
    _lin(495.0, 0.42, 0.12, 0.48, 0.16, "w"),    # above, centred → width
    _lin(660.0, 0.10, 0.46, 0.14, 0.54, "h"),    # left, centred → height (vertical text)
    _lin(60.0, 0.30, 0.40, 0.34, 0.44, "in"),    # inside → a feature dimension
    _lin(991.0, 0.86, 0.90, 0.96, 0.95, "tbl"),  # title block, bottom right
    _lin(911.0, 0.90, 0.48, 0.98, 0.52, "far"),  # right, but far beyond the band
]


def test_width_and_height_come_from_their_bands_not_from_magnitude():
    b = bind_plate_extent(OUTLINE, SHEET)
    assert b.width is not None and b.width.value == 495.0 and b.width.side == "above"
    assert b.height is not None and b.height.value == 660.0 and b.height.side == "left"
    assert b.candidates == 2
    assert "inside=1" in b.notes and "elsewhere=2" in b.notes


def test_chained_segments_yield_the_overall():
    chained = [
        _lin(100.0, 0.22, 0.12, 0.26, 0.16),
        _lin(200.0, 0.34, 0.12, 0.38, 0.16),
        _lin(195.0, 0.56, 0.12, 0.60, 0.16),
        _lin(495.0, 0.43, 0.06, 0.47, 0.10),  # the outer row, the overall
    ]
    b = bind_plate_extent(OUTLINE, chained)
    assert b.width is not None and b.width.value == 495.0
    assert b.height is None


def test_a_neighbouring_view_does_not_supply_the_extent():
    """A side view's width callout sits above the SIDE view — outside the front view's
    horizontal band — however large its number."""
    side = [_lin(1150.0, 0.80, 0.12, 0.86, 0.16)]
    b = bind_plate_extent(OUTLINE, side)
    assert b.width is None and b.height is None


def test_small_outline_binds_nothing():
    b = bind_plate_extent((0.5, 0.5, 0.52, 0.52), SHEET)
    assert b.width is None and b.height is None
    assert "outline_too_small" in b.notes


def test_other_pages_are_ignored():
    p2 = [PositionedLinear(495.0, (0.42, 0.12, 0.48, 0.16), page=2)]
    assert bind_plate_extent(OUTLINE, p2, page=1).width is None


def test_to_dict_is_json_shaped():
    d = bind_plate_extent(OUTLINE, SHEET).to_dict()
    assert d["width"]["value"] == 495.0 and d["height"]["side"] == "left"
    assert d["outline"] == [0.2, 0.2, 0.7, 0.8]


# ── normalising region bboxes ────────────────────────────────────────────────


class _Dim:
    def __init__(self, kind, value, bbox, page=1, region_id=None):
        self.kind, self.value, self.bbox, self.page, self.region_id = kind, value, bbox, page, region_id


def test_pdf_points_normalise_at_the_render_dpi():
    # A4 at 200 DPI: 1654 x 2339 px; the same page in points is 595 x 842.
    dims = [_Dim("linear", 495.0, [297.5, 42.1, 320.0, 50.0], region_id="r1")]
    out = positioned_linears(dims, (1654, 2339), units_per_px=72.0 / 200.0)
    assert len(out) == 1
    assert abs(out[0].bbox[0] - 0.5) < 0.01 and abs(out[0].bbox[1] - 0.05) < 0.01
    assert out[0].region_id == "r1"


def test_pixel_bboxes_that_do_not_fit_points_fall_back_to_pixels():
    dims = [_Dim("linear", 495.0, [1200, 100, 1300, 130])]
    out = positioned_linears(dims, (1654, 2339), units_per_px=72.0 / 200.0)
    assert len(out) == 1 and abs(out[0].bbox[0] - 1200 / 1654) < 1e-6


def test_unpositioned_and_non_linear_dims_are_skipped():
    dims = [
        _Dim("diameter", 9.0, [10, 10, 20, 20]),
        _Dim("linear", 50.0, None),
        _Dim("linear", 0.0, [10, 10, 20, 20]),
        _Dim("linear", 50.0, [99999, 10, 99999, 20]),
        {"kind": "linear", "value": 40.0, "bbox": [10, 10, 20, 20], "page": 1},
    ]
    out = positioned_linears(dims, (1000, 1000))
    assert [d.value for d in out] == [40.0], "dict input works; everything else is dropped"


# ── through ir_from_constraints ─────────────────────────────────────────────


def test_positioned_extent_beats_the_largest_linears_and_says_so():
    ocr = "PLATE SS400 t6 495 mm 660 mm 991 mm 911 mm 60 mm"
    graph = build_constraint_graph(ocr, part_family="plate")
    bound = bind_plate_extent(OUTLINE, SHEET)
    ir, _ = ir_from_constraints(graph, ocr, positioned=bound)
    assert ir is not None
    plate = ir["entities"][0]
    assert (plate["width"], plate["height"]) == (495.0, 660.0)
    srcs = {d["id"]: d["source"] for d in ir["dimensions"] if d["id"] in ("d_w", "d_h")}
    assert srcs == {"d_w": "ocr_positioned", "d_h": "ocr_positioned"}
    assert ir["metadata"]["extent_binding"]["width"]["value"] == 495.0
    assert ir["ops"][0]["height"] == 6.0

    # Without a binding the old guess stands, and is labelled as the guess it is.
    unbound, _ = ir_from_constraints(graph, ocr)
    assert (unbound["entities"][0]["width"], unbound["entities"][0]["height"]) == (991.0, 911.0)
    assert {d["source"] for d in unbound["dimensions"] if d["id"] in ("d_w", "d_h")} == {"extent_guess"}


def test_one_bound_axis_takes_the_largest_remaining_linear_for_the_other():
    ocr = "495 mm 660 mm 991 mm"
    graph = build_constraint_graph(ocr, part_family="plate")
    bound = bind_plate_extent(OUTLINE, [SHEET[0]])  # width only
    ir, _ = ir_from_constraints(graph, ocr, positioned=bound)
    assert ir["entities"][0]["width"] == 495.0
    assert ir["entities"][0]["height"] == 991.0, "the largest linear that is not the bound width"
    srcs = {d["id"]: d["source"] for d in ir["dimensions"] if d["id"] in ("d_w", "d_h")}
    assert srcs == {"d_w": "ocr_positioned", "d_h": "extent_guess"}


def test_explicit_wxh_callout_still_wins():
    ocr = "PLATE 120 x 80 t=6 495 mm 660 mm"
    graph = build_constraint_graph(ocr, part_family="plate")
    ir, _ = ir_from_constraints(graph, ocr, positioned=bind_plate_extent(OUTLINE, SHEET))
    assert (ir["entities"][0]["width"], ir["entities"][0]["height"]) == (120.0, 80.0)


def test_a_hole_grid_callout_is_not_a_plate_extent():
    ocr = "2x3-φ6 120 x 80 t=6"
    graph = build_constraint_graph(ocr, part_family="plate")
    ir, _ = ir_from_constraints(graph, ocr)
    assert (ir["entities"][0]["width"], ir["entities"][0]["height"]) == (120.0, 80.0)


def test_the_resolver_ranks_a_positioned_reading_above_a_guess_and_below_a_callout():
    assert _EVIDENCE_RANK["extent_guess"] < _EVIDENCE_RANK["ocr_positioned"] < _EVIDENCE_RANK["ocr_callout"]


# ── slice two: spans and scale (pure; the detector is tested in vision) ──────

from factory_kernel.dimension_binding import Span, bind_spans, estimate_scale  # noqa: E402


def _span(axis, lo, hi, pos, px):
    if axis == "x":
        return Span("x", (lo, pos), (hi, pos), px)
    return Span("y", (pos, lo), (pos, hi), px)


def test_a_span_that_is_the_outline_names_its_axis_over_the_band():
    spans = [_span("x", 0.20, 0.70, 0.86, 300.0)]
    linears = [
        _lin(495.0, 0.43, 0.82, 0.47, 0.85, "w"),   # on the line
        _lin(991.0, 0.43, 0.90, 0.47, 0.93, "big"), # in the band, bigger, on no line
    ]
    b = bind_plate_extent(OUTLINE, linears, spans=spans)
    assert b.width is not None and b.width.value == 495.0 and b.width.source == "ink_span"
    assert b.height is None


def test_scale_from_one_span_measures_the_unbound_axis():
    spans = [_span("x", 0.20, 0.70, 0.86, 300.0)]
    linears = [_lin(495.0, 0.43, 0.82, 0.47, 0.85, "w")]
    b = bind_plate_extent(OUTLINE, linears, spans=spans, outline_px=(300.0, 400.0))
    assert b.height is not None and b.height.source == "cv" and b.height.side == "measured"
    assert abs(b.height.value - 660.0) < 0.5
    assert b.scale is not None and b.scale.support == 1


def test_a_bound_axis_that_disagrees_with_the_scale_is_noted_not_overruled():
    spans = [_span("x", 0.20, 0.70, 0.86, 300.0)]
    linears = [
        _lin(495.0, 0.43, 0.82, 0.47, 0.85, "w"),
        _lin(911.0, 0.10, 0.46, 0.14, 0.54, "h"),   # in the height band, no line: 400 px is 660, not 911
    ]
    b = bind_plate_extent(OUTLINE, linears, spans=spans, outline_px=(300.0, 400.0))
    assert b.height is not None and b.height.value == 911.0 and b.height.source == "ocr_positioned"
    assert any(n.startswith("height_disagrees_with_scale:911.0_vs_660") for n in b.notes), b.notes


def test_estimate_scale_reports_outliers_and_needs_no_majority():
    a = bind_spans([_span("x", 0.2, 0.7, 0.86, 300.0)], [_lin(495.0, 0.43, 0.82, 0.47, 0.85, "w")])
    b = bind_spans([_span("x", 0.3, 0.4, 0.5, 150.0)], [_lin(60.0, 0.33, 0.47, 0.37, 0.49, "in")])
    s = estimate_scale([*a, *b])
    assert s is not None and s.support == 1 and len(s.outliers) == 1
    assert estimate_scale([]) is None


def test_a_number_binds_to_one_span_only():
    spans = [_span("x", 0.2, 0.7, 0.86, 300.0), _span("x", 0.2, 0.7, 0.90, 300.0)]
    bound = bind_spans(spans, [_lin(495.0, 0.43, 0.84, 0.47, 0.88, "w")])
    assert len(bound) == 1


# ── the outer row of a stack, and the scale one bound axis gives ─────────────
#
# All four measured on normaldrawing_1 (2026-09-05), where the lane bound a 1150 x 600
# plate as 57 x 50, then 1150 x 475, then 1150 x 13.

WIDE = (0.20, 0.20, 0.70, 0.55)   # ow=0.50 oh=0.35, so there is page below it for two rows


def test_the_overall_sits_outside_the_chain_that_details_it():
    """The measured failure. `1150` sat 0.67 of the plate's height below it — outside the
    near band — with the 100|475|475|100 chain row between, so the lane bound a chain
    term and called it the width."""
    b = bind_plate_extent(WIDE, [
        _lin(475.0, 0.55, 0.60, 0.60, 0.64),   # the chain row, near and off-centre
        _lin(1150.0, 0.43, 0.74, 0.47, 0.78),  # the overall, far and dead centre
    ])
    assert b.width is not None and b.width.value == 1150.0, b.notes
    assert b.width.side == "below"


def test_a_far_number_with_no_row_between_it_and_the_part_is_not_the_extent():
    """The stack is what earns the distance. Without a near row on that side, a centred
    number out there belongs to another view or another axis — the `far` 911 of the
    fixture above is exactly this, and it must still lose."""
    b = bind_plate_extent(WIDE, [_lin(1150.0, 0.43, 0.74, 0.47, 0.78)])
    assert b.width is None, b.width
    assert "elsewhere=1" in b.notes


def test_the_outer_row_must_be_on_the_side_the_chain_is_on():
    """A near row ABOVE does not license a far row BELOW: they are not one stack."""
    b = bind_plate_extent(WIDE, [
        _lin(475.0, 0.43, 0.10, 0.47, 0.14),   # near, above
        _lin(1150.0, 0.43, 0.74, 0.47, 0.78),  # far, below — a different side
    ])
    assert b.width is not None and b.width.value == 475.0, b.notes


def test_one_bound_axis_and_the_outline_pixels_are_a_scale():
    """Three of the five customer sheets bind no dimension LINE at all (the detector
    cannot see their thin lines), so without this the other axis has no measurement to
    fall back on and takes whatever callout sits beside the part."""
    b = bind_plate_extent(
        OUTLINE,
        [_lin(495.0, 0.42, 0.12, 0.48, 0.16, "w")],
        outline_px=(2500.0, 3000.0),
    )
    assert "scale_from_bound_axis" in b.notes
    assert b.height is not None and b.height.side == "measured"
    assert b.height.source == "cv"
    # 2500 px / 495 mm = 5.0505 px/mm; 3000 px at that scale is 594 mm
    assert 593.0 <= b.height.value <= 595.0, b.height


def test_a_callout_that_cannot_be_its_own_axis_is_measured_instead():
    """A handwritten phi-13 whose phi the OCR dropped bound as the plate's HEIGHT: 13 mm
    against 516 mm of pixels. That is not a disagreement about a value, so unlike an
    ordinary one it does not stand."""
    b = bind_plate_extent(
        OUTLINE,
        [
            _lin(495.0, 0.42, 0.12, 0.48, 0.16, "w"),
            _lin(13.0, 0.10, 0.46, 0.14, 0.54, "phi"),
        ],
        outline_px=(2500.0, 3000.0),
    )
    assert any(n.startswith("height_rejected_vs_scale:13.0") for n in b.notes), b.notes
    assert b.height is not None and b.height.side == "measured"
    assert 593.0 <= b.height.value <= 595.0


def test_an_ordinary_disagreement_is_still_only_recorded():
    """The gate is for the category error, not for a rounded value or a part drawn a
    little out of scale — those are still reported and still stand."""
    b = bind_plate_extent(
        OUTLINE,
        [
            _lin(495.0, 0.42, 0.12, 0.48, 0.16, "w"),
            _lin(660.0, 0.10, 0.46, 0.14, 0.54, "h"),
        ],
        outline_px=(2500.0, 3000.0),
    )
    assert b.height is not None and b.height.value == 660.0
    assert b.height.side == "left", "the read stands"
    assert any(n.startswith("height_disagrees_with_scale") for n in b.notes), b.notes


# ── a W×H callout no longer wins by default ─────────────────────────────────
#
# Measured 2026-09-06 on normaldrawing_1 under PRODUCTION OCR (orientations 0,90,270):
# a handwritten stock note read as `51×40` beat the outline's own dimension bands, which
# had 1150 × 550 — the sheet's own statement of its extent. 95.6 % error against 8.3 %.
# The callout did not outrank the bands; it RETURNED before they were consulted.

def test_a_bare_wxh_loses_to_the_outlines_own_bands():
    """The measured failure. Nothing beside `51×40` says it is an outline, and it
    contradicts the bands by a factor of 22."""
    ocr = "0 - 0 -- 50 - ’ - 51x40 -- 1150 550"  # verbatim shape from the sheet
    graph = build_constraint_graph(ocr, part_family="plate")
    positioned = bind_plate_extent(
        WIDE,
        [_lin(1150.0, 0.43, 0.74, 0.47, 0.78), _lin(550.0, 0.10, 0.36, 0.14, 0.40)],
    )
    ir, _ = ir_from_constraints(graph, ocr, positioned=positioned)
    w, h = ir["entities"][0]["width"], ir["entities"][0]["height"]
    assert (w, h) != (51.0, 40.0), "the stock note must not be the outline"
    assert 1150.0 in (w, h), (w, h)


def test_a_wxh_that_reads_like_an_outline_statement_still_wins():
    """`PLATE`, a material, a gauge — the company an outline statement keeps. This is
    what separates a title-block statement from a note in the margin, and it is why
    `test_explicit_wxh_callout_still_wins` above is still true."""
    for ocr in (
        "PLATE 120 x 80 t=6 495 mm 660 mm",
        "\u6750\u8cea SUS304 t6 120 x 80 \u6570\u91cf 1 495 mm 660 mm",
    ):
        graph = build_constraint_graph(ocr, part_family="plate")
        ir, _ = ir_from_constraints(graph, ocr, positioned=bind_plate_extent(OUTLINE, SHEET))
        assert (ir["entities"][0]["width"], ir["entities"][0]["height"]) == (120.0, 80.0), ocr


def test_a_bare_wxh_that_agrees_with_the_bands_is_not_disturbed():
    """The rule fires on CONTRADICTION, not on the absence of a label — a callout that
    matches the bands is the same reading twice and must be left alone."""
    ocr = "120 x 80 t=6"
    graph = build_constraint_graph(ocr, part_family="plate")
    positioned = bind_plate_extent(
        WIDE,
        [_lin(120.0, 0.43, 0.74, 0.47, 0.78), _lin(80.0, 0.10, 0.36, 0.14, 0.40)],
    )
    ir, _ = ir_from_constraints(graph, ocr, positioned=positioned)
    assert (ir["entities"][0]["width"], ir["entities"][0]["height"]) == (120.0, 80.0)


def test_with_no_positioned_binding_the_callout_stands():
    """There is nothing to contradict it. A callout is still far better than the
    largest-two-linears guess it would otherwise fall through to."""
    ocr = "0 - 0 -- 50 - ’ - 51x40 -- 1150 550"  # verbatim shape from the sheet
    graph = build_constraint_graph(ocr, part_family="plate")
    ir, _ = ir_from_constraints(graph, ocr, positioned=None)
    assert (ir["entities"][0]["width"], ir["entities"][0]["height"]) == (51.0, 40.0)
