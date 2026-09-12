"""The circle detector looks again on the part crop -- only as far as the sheet vouches.

MEASURED 2026-09-11 on 4117-NGN, a clean CAD export of a 150 x 200 plate with eight
holes on the intersections of two dimension chains. The production Hough threshold,
tuned to heavy scan ink, found 0 of them on the page. On the part crop the ladder found
2, 7 and 8 at accumulators 60 / 40 / 30, every one within 0.3 mm of a chain station.

Relaxing a threshold is how a detector starts seeing things that are not there, so the
relaxed pass admits a circle only when something on the drawing vouches for it:

  * a chain station under its centre (the OCR'd chain, or the ends of the dimension
    lines the ink lane measured -- the same fact with no text at all);
  * a printed φ its size matches;
  * a row or column: another ring-verified circle on the same centreline. Holes sit on
    dimensioned centrelines in rows and columns; the artefacts a relaxed detector admits
    do not line up with a hole to a millimetre AND with each other.

A single circle with none of these is not a hole. These sheets are drawn here, so the
rules are tested rather than the drawing.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.geometry_cv import (  # noqa: E402
    HoleInPart,
    PartOutline,
    _aligned,
    _ink_stations_mm,
    extract_cv_geometry,
)

W, H = 1100, 1400
PX0, PY0, PW, PH = 250, 300, 600, 800          # the part on the page, px
W_MM, H_MM = 150.0, 200.0
SX = [25.0, 55.0, 95.0, 125.0]
SY = [20.0, 50.0, 150.0, 180.0]
# Φ8.4 at the inner x stations on the outer y stations; Φ3.4 the other way round.
TRUTH = [(55.0, 180.0, 8.4), (95.0, 180.0, 8.4), (55.0, 20.0, 8.4), (95.0, 20.0, 8.4),
         (25.0, 150.0, 3.4), (125.0, 150.0, 3.4), (25.0, 50.0, 3.4), (125.0, 50.0, 3.4)]


def _px(x_mm, y_mm):
    return int(PX0 + x_mm / W_MM * PW), int(PY0 + (1.0 - y_mm / H_MM) * PH)


def _sheet(tmp: Path, holes, *, name="s.png", extra=()):
    img = np.full((H, W), 255, np.uint8)
    cv2.rectangle(img, (40, 60), (W - 40, H - 60), 0, 1)                       # frame
    cv2.rectangle(img, (PX0, PY0), (PX0 + PW, PY0 + PH), 0, 2)                # part
    for x_mm, y_mm, d_mm in list(holes) + list(extra):
        r = int(round(d_mm / 2.0 / W_MM * PW))
        # 2 px, anti-aliased: what a rasterised PDF's hole circle looks like. A 1 px
        # aliased ring is thinner than any real render and yields no Hough candidate
        # at ANY accumulator -- which tests the fixture, not the rule.
        cv2.circle(img, _px(x_mm, y_mm), max(2, r), 0, 2, lineType=cv2.LINE_AA)
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def _mm(geom):
    return sorted((round(h.u * W_MM, 1), round((1 - h.v) * H_MM, 1), h.diameter_mm)
                  for h in geom.holes)


def _each_hole_is_within(geom, tol_mm):
    """Every found hole sits within ``tol_mm`` of SOME truth hole, and every truth hole
    is found. Matched by nearest neighbour: a sort order cannot be trusted to pair
    unsnapped measurements with the truth list."""
    found = [(h.u * W_MM, (1 - h.v) * H_MM) for h in geom.holes]
    for tx, ty, _d in TRUTH:
        assert any(abs(x - tx) <= tol_mm and abs(y - ty) <= tol_mm for x, y in found), (tx, ty, found)
    for x, y in found:
        assert any(abs(x - tx) <= tol_mm and abs(y - ty) <= tol_mm for tx, ty, _d in TRUTH), (x, y)


def test_the_page_pass_alone_misses_thin_holes(tmp_path: Path) -> None:
    """The premise: the production threshold is for scan ink."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH))
    assert len(geom.holes) < len(TRUTH)


def test_with_chain_stations_every_hole_is_found_on_the_crop(tmp_path: Path) -> None:
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH), part_mm=(W_MM, H_MM),
                               expected_holes=8, stations=(SX, SY))
    assert len(geom.holes) == 8, geom.notes
    _each_hole_is_within(geom, 1.0)
    assert all(h.corroborated_by == "station" for h in geom.holes)


def test_a_station_snaps_the_centre_exactly(tmp_path: Path) -> None:
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH), part_mm=(W_MM, H_MM),
                               stations=(SX, SY))
    xs = {round(h.u * W_MM, 3) for h in geom.holes}
    assert xs <= set(SX), xs


def test_printed_phi_sizes_the_hole_and_corroborates_it(tmp_path: Path) -> None:
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH), part_mm=(W_MM, H_MM),
                               expected_holes=8, printed_mm=[8.4, 3.4])
    assert len(geom.holes) == 8, geom.notes
    assert {h.diameter_mm for h in geom.holes} == {8.4, 3.4}


def test_a_row_of_holes_vouches_for_itself_with_no_text_at_all(tmp_path: Path) -> None:
    """The OCR read nothing on 4117-NGN; the holes still sit in rows and columns."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH), part_mm=(W_MM, H_MM),
                               expected_holes=8)
    assert len(geom.holes) == 8, geom.notes
    assert {h.corroborated_by for h in geom.holes} <= {"aligned", "ink_station"}
    _each_hole_is_within(geom, 1.0)


def test_a_lone_circle_with_nothing_vouching_is_not_a_hole(tmp_path: Path) -> None:
    """One circle, no text, no row, no column: the relaxed pass may not invent it."""
    lone = [(70.0, 100.0, 6.0)]
    geom = extract_cv_geometry(_sheet(tmp_path, lone, name="lone.png"),
                               part_mm=(W_MM, H_MM), expected_holes=1)
    assert geom.holes == [], geom.notes


def test_a_circle_off_every_row_and_column_is_not_admitted(tmp_path: Path) -> None:
    """Relaxation finds fainter rings; the sheet decides which are holes."""
    stray = [(70.0, 100.0, 6.0)]                       # on no station, in no row or column
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, extra=stray), part_mm=(W_MM, H_MM),
                               expected_holes=8, stations=(SX, SY))
    assert (70.0, 100.0) not in {(x, y) for x, y, _ in _mm(geom)}
    geom2 = extract_cv_geometry(_sheet(tmp_path, TRUTH, name="s2.png", extra=stray),
                                part_mm=(W_MM, H_MM), expected_holes=8)
    assert (70.0, 100.0) not in {(x, y) for x, y, _ in _mm(geom2)}


def test_an_explicit_accumulator_disables_the_ladder(tmp_path: Path) -> None:
    """A caller that pins the threshold gets exactly that threshold."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH), circle_accumulator=150.0,
                               part_mm=(W_MM, H_MM), stations=(SX, SY))
    assert not any(n.startswith("cv_relaxed") for n in geom.notes)


# ── density: a level that reads everything as a ring is noise ─────────────────────

# Sixty small circles on a grid that sits OFF every station: what a busy sheet's
# arrowheads, glyphs and arcs look like to a relaxed detector. MEASURED 2026-09-11 on
# 013-HT: alignment alone admitted 292 "holes" -- at that density everything aligns.
NOISE = [(x, y, 4.0) for x in (10.0, 40.0, 70.0, 80.0, 110.0, 140.0)
         for y in (35.0, 65.0, 85.0, 100.0, 115.0, 130.0, 165.0, 195.0, 8.0, 42.0)]


def test_a_dense_level_cannot_be_vouched_for_by_alignment(tmp_path: Path) -> None:
    # `expected_holes=8`: the ladder is a search for holes the sheet SAYS exist, and
    # with nothing stated it no longer runs at all (590-260625-9253-MH, 2026-09-12).
    # This test is about what happens once it DOES reach a dense level, so the sheet
    # states a count -- and still no station and no printed φ, so alignment remains
    # the only voucher on offer, and it must be refused.
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, extra=NOISE), part_mm=(W_MM, H_MM),
                               expected_holes=8)
    # What the rule promises: never more than the budget, the dense level is named,
    # and nothing accepted came FROM the dense level. (A regular pattern of non-holes
    # can still align with itself on a sparse level -- that is what the feature cap
    # and the verifier downstream are for; this rule bounds the detector, not the sheet.)
    assert len(geom.holes) <= 20, (len(geom.holes), geom.notes)
    dense = [n for n in geom.notes if n.startswith("cv_relax_dense_level=")]
    assert dense, geom.notes
    dense_acc = dense[0].split("=", 1)[1].split(":", 1)[0]
    assert "cv_relaxed_accumulator=%s" % dense_acc not in geom.notes, geom.notes


def test_stations_still_pick_the_true_holes_out_of_a_dense_level(tmp_path: Path) -> None:
    """Independent evidence keeps working where density-dependent evidence stops."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, name="dense2.png", extra=NOISE),
                               part_mm=(W_MM, H_MM), expected_holes=8, stations=(SX, SY))
    found = {(round(h.u * W_MM), round((1 - h.v) * H_MM)) for h in geom.holes}
    assert found <= {(round(x), round(y)) for x, y, _ in TRUTH}, found
    assert len(found) >= 6, (found, geom.notes)


def test_on_a_dense_level_size_alone_is_not_evidence(tmp_path: Path) -> None:
    """MEASURED 2026-09-11 on 074-NAM: seven "Ø12 holes" admitted from an 85-candidate
    level because each measured within 25 % of the one printed φ, none on a station.
    The noise grid here is drawn Ø4 and the sheet "prints" φ4: on the dense level not
    one of those rings may be admitted by size, while stations still pick the truth."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, name="dense3.png", extra=NOISE),
                               part_mm=(W_MM, H_MM), expected_holes=8,
                               stations=(SX, SY), printed_mm=[4.0])
    noise_xy = {(round(x), round(y)) for x, y, _ in NOISE}
    admitted_noise = [(round(h.u * W_MM), round((1 - h.v) * H_MM)) for h in geom.holes
                      if h.corroborated_by == "printed_phi"
                      and (round(h.u * W_MM), round((1 - h.v) * H_MM)) in noise_xy]
    assert admitted_noise == [], (admitted_noise, geom.notes)
    assert {(round(h.u * W_MM), round((1 - h.v) * H_MM)) for h in geom.holes} <= \
        {(round(x), round(y)) for x, y, _ in TRUTH} | noise_xy
    assert any(h.corroborated_by == "station" for h in geom.holes), geom.notes


# ── overlap: a hole and its countersink are one hole, and cannot vouch for each other ─

from engineering_parser.geometry_cv import _merge_overlapping  # noqa: E402

# Each truth hole drawn with a second, larger concentric ring: what a countersink or a
# counterbore looks like. MEASURED 2026-09-11 on RK01-00-002: the through-hole, its
# outer ring and the same ring found on two ladder levels all "aligned" with each other
# and shipped as four holes where there was one.
CSK = [(x, y, d * 1.6) for x, y, d in TRUTH]


def test_a_countersink_ring_does_not_become_a_second_hole(tmp_path: Path) -> None:
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, extra=CSK), part_mm=(W_MM, H_MM),
                               expected_holes=8, stations=(SX, SY))
    assert len(geom.holes) == 8, (_mm(geom), geom.notes)
    _each_hole_is_within(geom, 1.0)


def test_the_through_hole_is_the_one_kept(tmp_path: Path) -> None:
    """Of the two rings, the smaller is the hole that goes through the part."""
    geom = extract_cv_geometry(_sheet(tmp_path, TRUTH, name="csk2.png", extra=CSK),
                               part_mm=(W_MM, H_MM), expected_holes=8, printed_mm=[8.4, 3.4])
    assert {h.diameter_mm for h in geom.holes} <= {8.4, 3.4}, [h.diameter_mm for h in geom.holes]


def test_overlapping_detections_merge_to_the_best_vouched_then_smaller() -> None:
    a = HoleInPart(u=0.3, v=0.3, radius_frac=0.03, diameter_mm=8.0, corroborated_by="aligned")
    b = HoleInPart(u=0.301, v=0.3, radius_frac=0.05, diameter_mm=13.0, corroborated_by="station")
    c = HoleInPart(u=0.3, v=0.302, radius_frac=0.02, diameter_mm=5.0, corroborated_by="aligned")
    kept = _merge_overlapping([a, b, c], 0.005, 0.005)
    assert kept == [b]                      # the station-vouched ring wins outright
    kept2 = _merge_overlapping([a, c], 0.005, 0.005)
    assert kept2 == [c]                     # equal vouching: the smaller ring is the hole


def test_a_ring_of_the_same_hole_is_not_an_alignment_partner() -> None:
    a = HoleInPart(u=0.3, v=0.3, radius_frac=0.03, diameter_mm=8.0)
    b = HoleInPart(u=0.3, v=0.3, radius_frac=0.05, diameter_mm=13.0)      # same place
    assert _aligned([a, b], 0.005, 0.005) == []


def test_a_partner_of_a_very_different_size_does_not_vouch() -> None:
    a = HoleInPart(u=0.3, v=0.3, radius_frac=0.03, diameter_mm=8.0)
    b = HoleInPart(u=0.3, v=0.7, radius_frac=0.01, diameter_mm=2.0)       # same column, tiny
    assert _aligned([a, b], 0.005, 0.005) == []
    c = HoleInPart(u=0.3, v=0.7, radius_frac=0.03, diameter_mm=8.4)       # same column, alike
    assert set(map(id, _aligned([a, c], 0.005, 0.005))) == {id(a), id(c)}


# ── the two ink helpers on their own ──────────────────────────────────────────────

def test_alignment_needs_a_partner() -> None:
    a = HoleInPart(u=0.2, v=0.2, radius_frac=0.02)
    b = HoleInPart(u=0.2, v=0.7, radius_frac=0.02)          # same column as a
    c = HoleInPart(u=0.55, v=0.45, radius_frac=0.02)        # alone
    out = _aligned([a, b, c], 0.005, 0.005)
    assert a in out and b in out and c not in out


def test_ink_stations_come_from_the_dimension_lines_ends(tmp_path: Path) -> None:
    """The ends of an `x` dimension line are x stations, in part mm, y-up."""
    from engineering_parser import ink_dimensions as ID

    page = _sheet(tmp_path, [], name="blank.png")
    outline = PartOutline(points=[], bbox=(PX0 / W, PY0 / H, (PX0 + PW) / W, (PY0 + PH) / H),
                          area_frac=0.3, is_rectangular=True, corner_count=4,
                          px_bbox=(float(PX0), float(PY0), float(PX0 + PW), float(PY0 + PH)))
    # a fake detector: one x-line from station 25 to 55, one y-line from 20 to 50 (mm)
    x_a, x_b = PX0 + 25 / W_MM * PW, PX0 + 55 / W_MM * PW
    y_a, y_b = PY0 + (1 - 20 / H_MM) * PH, PY0 + (1 - 50 / H_MM) * PH
    lines = [
        ID.DimLine(axis="x", start=(x_a / W, 0.1), end=(x_b / W, 0.1), span_px=x_b - x_a,
                   px=(x_a, 0.1 * H, x_b, 0.1 * H)),
        ID.DimLine(axis="y", start=(0.1, y_b / H), end=(0.1, y_a / H), span_px=y_a - y_b,
                   px=(0.1 * W, y_b, 0.1 * W, y_a)),
    ]
    real = ID.detect_dimension_lines
    ID.detect_dimension_lines = lambda p, **k: (lines, [])
    try:
        sx, sy = _ink_stations_mm(page, outline, (W_MM, H_MM))
    finally:
        ID.detect_dimension_lines = real
    assert [round(v) for v in sx] == [25, 55], sx
    assert [round(v) for v in sy] == [20, 50], sy
