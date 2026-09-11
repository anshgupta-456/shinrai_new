"""The profile is MEASURED, never named.

An outline has two halves and they come from different evidence. The SHAPE is measured —
`geometry_cv.detect_part_outline` traces the boundary and reports its corners — and the
SIZE comes from the dimensions the sheet states. `profile_to_mm` fits the one onto the
other.

MEASURED 2026-09-11 on `407-260624-1798-HX-CAD-407`, a notched SUS304 4t blank:

    detect_part_outline -> corners=6, rectangular=False, aspect 2.215 (true 2.131)
    pipeline_a.py:161   -> `outline_bbox = outline.bbox`

The six corners were detected and thrown away one line later, and the emitted rectangle
carried **26.7 % more material** than the part.

This module knows nothing about L-shapes, and must not. A first attempt DID build the
notch from label names (`Top/Bottom/Left Section`) and was deleted: it describes exactly
one topology, and the next drawing is a T, a trapezoid, or a blank with two notches. A
reader that recognises named shapes only ever reads the shapes someone already named.
"""
from __future__ import annotations

from factory_kernel.ir_from_constraints import profile_to_mm

# The verbatim contour of that drawing, normalised to the page, as CV returned it.
REAL_L_CONTOUR = [
    (0.711, 0.180), (0.159, 0.182), (0.159, 0.389),
    (0.451, 0.388), (0.452, 0.524), (0.711, 0.523),
]


def test_the_measured_outline_is_fitted_to_the_read_extent() -> None:
    """Exactly as wide and as tall as the drawing says."""
    pts = profile_to_mm(REAL_L_CONTOUR, 1394.0, 654.0)
    assert max(p[0] for p in pts) == 1394.0
    assert min(p[0] for p in pts) == 0.0
    assert max(p[1] for p in pts) == 654.0
    assert min(p[1] for p in pts) == 0.0


def test_every_measured_corner_survives() -> None:
    """Six corners in, six corners out — the bounding box is not the part."""
    assert len(profile_to_mm(REAL_L_CONTOUR, 1394.0, 654.0)) == 6


def test_the_area_is_less_than_the_bounding_box() -> None:
    """The whole point. A notched blank is not its own bounding rectangle."""
    pts = profile_to_mm(REAL_L_CONTOUR, 1394.0, 654.0)
    area = abs(sum(
        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        for i in range(len(pts))
    )) / 2.0
    box = 1394.0 * 654.0
    assert area < box
    # and by a margin that matters to a quote, not a rounding
    assert (box - area) / box > 0.15


def test_y_is_flipped_because_image_rows_grow_downward() -> None:
    """A contour read off a page has Y increasing DOWN; a profile has it increasing UP.
    Getting this wrong mirrors the part and nothing else complains."""
    top_of_page = min(p[1] for p in REAL_L_CONTOUR)      # smallest v = highest on page
    pts = profile_to_mm(REAL_L_CONTOUR, 100.0, 100.0)
    idx = [p[1] for p in REAL_L_CONTOUR].index(top_of_page)
    assert pts[idx][1] == 100.0, "the topmost page point must become the highest y"


def test_a_square_contour_maps_to_the_stated_rectangle() -> None:
    # Page order is top-left, top-right, bottom-right, bottom-left; after the Y flip
    # the first point is the TOP-left of the profile, so y starts high.
    square = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.6), (0.2, 0.6)]
    assert profile_to_mm(square, 200.0, 50.0) == [
        [0.0, 50.0], [200.0, 50.0], [200.0, 0.0], [0.0, 0.0],
    ]


# --- the refusals ------------------------------------------------------------------

def test_no_contour_means_the_rectangle_it_always_emitted() -> None:
    assert profile_to_mm(None, 100.0, 50.0) is None
    assert profile_to_mm([], 100.0, 50.0) is None


def test_too_few_corners_is_not_a_profile() -> None:
    assert profile_to_mm([(0.1, 0.1), (0.9, 0.1), (0.5, 0.8)], 100.0, 50.0) is None


def test_a_degenerate_contour_is_refused() -> None:
    """All points on one line — scaling it would divide by zero."""
    flat = [(0.1, 0.5), (0.4, 0.5), (0.7, 0.5), (0.9, 0.5)]
    assert profile_to_mm(flat, 100.0, 50.0) is None


def test_a_missing_extent_is_refused() -> None:
    assert profile_to_mm(REAL_L_CONTOUR, 0.0, 654.0) is None
    assert profile_to_mm(REAL_L_CONTOUR, 1394.0, -1.0) is None


# --- the wiring --------------------------------------------------------------------

def _pipeline_src() -> str:
    import io
    from pathlib import Path

    return io.open(
        Path(__file__).resolve().parents[2] / "vision" / "pipeline_a.py",
        encoding="utf-8",
    ).read()


def test_the_contour_is_carried_not_discarded() -> None:
    """`outline_bbox = outline.bbox` kept the box and dropped the shape."""
    src = _pipeline_src()
    assert "outline_poly = list(outline.points)" in src
    assert "profile_points=outline_poly" in src


def test_only_a_genuinely_non_rectangular_outline_is_carried() -> None:
    """A rectangle traced as a rectangle must stay the rect entity — the polygon path is
    for parts whose boundary actually turns.

    The guard is bounded at BOTH ends. Above `PROFILE_MAX_CORNERS` the contour is
    following ink rather than the part: every line meeting the plate's edge makes the
    tracer dart inward and back, and RK01-00-002's plain rectangle arrived here with 28
    corners and was modelled as a star its own holes fell outside of (2026-09-11).
    """
    src = _pipeline_src()
    assert "not outline.is_rectangular" in src
    assert "4 < outline.corner_count <= PROFILE_MAX_CORNERS" in src


def _ocr_src() -> str:
    import io
    from pathlib import Path

    return io.open(
        Path(__file__).resolve().parents[2] / "vision" / "factory_ocr.py",
        encoding="utf-8",
    ).read()


def test_the_degraded_lane_measures_the_profile_too() -> None:
    """`_fallback_plate_ir` builds its OWN ir and never reaches Pipeline A, so the
    contour carried through `pipeline_a` does not arrive there. MEASURED 2026-09-11: a
    notched blank came back `outline_source=extent_pair` — a plain rectangle — on every
    run that degraded to this path, while the same file through Pipeline A produced the
    six-corner profile."""
    src = _ocr_src()
    assert "from engineering_parser.geometry_cv import detect_part_outline" in src
    assert "profile_to_mm(list(_outline.points), width, height)" in src


def test_that_lane_only_takes_a_genuinely_non_rectangular_contour() -> None:
    src = _ocr_src()
    assert "not _outline.is_rectangular" in src
    assert "4 < _outline.corner_count <= PROFILE_MAX_CORNERS" in src


def test_the_provenance_says_it_was_measured() -> None:
    """`labelled_sections` was the old, deleted, label-driven path. A field that still
    claims it would be lying about where the shape came from."""
    src = _ocr_src()
    assert '"measured_contour" if l_points else "extent_pair"' in src
    assert "labelled_sections" not in src


def test_the_read_extent_is_checked_against_the_drawn_proportions() -> None:
    """The contour measures the part's proportions, and the extent read from text has to
    agree. MEASURED 2026-09-11: the contour's aspect was 2.215 while the extent chosen
    from the linears was 740 x 654 — 1.13:1 — because 740 is a SECTION width, not the
    outline. The shape was right and the size was half the part, which is a wrong quote
    that looks entirely plausible."""
    src = _ocr_src()
    assert "EXTENT_ASPECT_TOL" in src
    assert "extent_aspect_mismatch" in src
    assert "getattr(_outline, 'aspect', 0.0)" in src


def test_the_tolerance_is_a_factor_not_a_rounding() -> None:
    """Ordinary disagreement between a read dimension and a drawn one is rounding; a
    FACTOR is a different number being read as the outline."""
    src = _ocr_src()
    assert 'FACTORY_EXTENT_ASPECT_TOL", "1.5"' in src


def test_a_contour_that_contradicts_the_read_extent_is_refused_not_just_flagged() -> None:
    """MEASURED 2026-09-11 on RK01-00-002 — a 38 x 80 x 3 ROUNDED RECTANGLE (4-R3), read
    correctly by the doc lane. The traced contour measured 1.54:1 against the part's
    0.475:1, so it was not this part's outline at all; it still came through as a
    six-corner polygon and the single placed hole landed OUTSIDE the material
    (`holes_off_plate`).

    The extent comes from a LABELLED dimension. A contour whose proportions contradict
    that by a factor is not the part, and using it is worse than the rectangle — it cuts
    a shape nobody drew. Warning about it is not enough; it has to be refused.
    """
    src = _ocr_src()
    gate = src.index("if _ratio > EXTENT_ASPECT_TOL:")
    tail = src[gate:gate + 2000]
    assert "_candidate = None" in tail, "the contradicting contour must be dropped"
    assert "l_points = _candidate" in tail, "an agreeing contour must still be used"


def test_an_uncomparable_aspect_still_accepts_the_contour() -> None:
    """Nothing contradicts it, so it stands — the check removes contradictions, it does
    not require corroboration."""
    src = _ocr_src()
    gate = src.index("if _ratio > EXTENT_ASPECT_TOL:")
    assert src[gate:gate + 2400].count("l_points = _candidate") >= 2
