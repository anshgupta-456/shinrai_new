"""ink_loops + loop_binding — propose every closed region; the callouts decide.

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

from engineering_parser import ink_loops, loop_binding  # noqa: E402

THIN = 2


def _blank(w=1400, h=1100):
    return np.full((h, w), 255, dtype=np.uint8)


def _ring_sheet(tmp_path: Path) -> Path:
    """The corpus failure, synthesised: a ring drawn at ONE weight, its annulus crossed by
    centrelines and bolt holes, with leaders reaching out to the callouts. The face lane
    cannot read this and the refuted full-ink lane reads the BORE."""
    page = _blank()
    cx, cy = 700, 520
    cv2.circle(page, (cx, cy), 300, 0, THIN)          # the part, Ø600 px
    cv2.circle(page, (cx, cy), 246, 0, THIN)          # the bore, Ø492 px
    for i in range(9):                                 # bolt circle on the annulus
        a = 2 * np.pi * i / 9
        px, py = int(cx + 273 * np.cos(a)), int(cy + 273 * np.sin(a))
        cv2.circle(page, (px, py), 22, 0, THIN)
    cv2.line(page, (cx - 380, cy), (cx + 380, cy), 0, THIN)   # centrelines, across it all
    cv2.line(page, (cx, cy - 380), (cx, cy + 380), 0, THIN)
    cv2.line(page, (cx + 212, cy - 212), (1180, 180), 0, THIN)  # leaders out to the text
    cv2.line(page, (cx + 174, cy - 174), (1100, 300), 0, THIN)
    out = tmp_path / "ring.png"
    cv2.imwrite(str(out), page)
    return out


def _plate_sheet(tmp_path: Path) -> Path:
    page = _blank()
    cv2.rectangle(page, (300, 250), (900, 650), 0, THIN)
    cv2.circle(page, (600, 450), 60, 0, THIN)
    cv2.line(page, (300, 720), (900, 720), 0, THIN)    # dimension row, outside
    out = tmp_path / "plate.png"
    cv2.imwrite(str(out), page)
    return out


# ── candidates ──────────────────────────────────────────────────────────────


def test_the_ring_boundary_is_a_candidate(tmp_path):
    """The whole point: the face lane returns nothing here and the refuted lane returns
    the BORE. This must propose the OUTER circle."""
    cands, notes = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    assert cands, notes
    part = max(cands, key=lambda c: c.area_frac)
    assert part.circularity > 0.85, (part.circularity, notes)
    # Ø600 px as drawn; the fill includes the stroke, the centreline correction removes it
    assert 580 <= part.centerline_d_px <= 615, (part.enclosing_d_px, part.stroke_px)
    # the leaders were de-spurred off the boundary rather than joining it
    assert part.aspect == pytest.approx(1.0, abs=0.08)


def test_a_plate_boundary_is_a_candidate(tmp_path):
    cands, notes = ink_loops.loop_candidates(_plate_sheet(tmp_path), dpi=200)
    assert cands, notes
    part = max(cands, key=lambda c: c.area_frac)
    x0, y0, x1, y1 = part.px_bbox
    assert abs((x1 - x0) - 600) <= 12 and abs((y1 - y0) - 400) <= 12, part.px_bbox
    assert part.circularity < 0.9  # a rectangle is not a circle


def test_the_sheet_frame_is_not_a_candidate(tmp_path):
    page = _blank()
    cv2.rectangle(page, (30, 30), (1369, 1069), 0, THIN)   # the frame
    cv2.rectangle(page, (400, 400), (700, 600), 0, THIN)   # the part
    out = tmp_path / "frame.png"
    cv2.imwrite(str(out), page)
    cands, notes = ink_loops.loop_candidates(out, dpi=200)
    assert cands, notes
    assert all(c.area_frac < 0.8 for c in cands), [c.area_frac for c in cands]
    assert any("rejected_frame=" in n for n in notes), notes


def test_the_bridge_is_never_smaller_than_the_open(monkeypatch, tmp_path):
    """Measured: a bridge under the open is erased by the open and the part stays split.
    The module raises the bridge and records that it did."""
    monkeypatch.setenv("FACTORY_INK_LOOP_BRIDGE_MM", "0.4")
    monkeypatch.setenv("FACTORY_INK_LOOP_OPEN_MM", "1.2")
    import importlib

    importlib.reload(ink_loops)
    try:
        img = cv2.imread(str(_plate_sheet(tmp_path)), cv2.IMREAD_GRAYSCALE)
        _solid, _labels, notes = ink_loops.solid_regions(img, dpi=200)
        assert any("bridge_raised_to_open=" in n for n in notes), notes
    finally:
        monkeypatch.delenv("FACTORY_INK_LOOP_BRIDGE_MM", raising=False)
        monkeypatch.delenv("FACTORY_INK_LOOP_OPEN_MM", raising=False)
        importlib.reload(ink_loops)


def test_missing_and_unreadable_pages_are_notes(tmp_path):
    assert ink_loops.loop_candidates(None) == ([], ["no_image"])
    assert ink_loops.loop_candidates(tmp_path / "nope.png") == ([], ["no_image"])
    bogus = tmp_path / "x.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    assert ink_loops.loop_candidates(bogus)[0] == []


def test_the_switches_are_registered_and_default_off():
    from factory_kernel.switches import ALLOWED_SWITCHES

    for name in (
        "FACTORY_INK_LOOPS", "FACTORY_INK_LOOP_SEAL_MM",
        "FACTORY_INK_LOOP_BRIDGE_MM", "FACTORY_INK_LOOP_OPEN_MM",
    ):
        assert name in ALLOWED_SWITCHES
    assert ink_loops.loop_candidates_enabled() is False


def test_the_record_is_json_shaped(tmp_path):
    import json

    cands, _n = ink_loops.loop_candidates(_plate_sheet(tmp_path), dpi=200)
    json.dumps([c.as_record() for c in cands])


# ── binding ─────────────────────────────────────────────────────────────────


def test_parse_diameters_reads_the_japanese_callout_forms():
    got = loop_binding.parse_diameters(["Ø61", "9-Ø4.5 PCD56", "2-φ6 貫通", "⌀50", "t=1.6"])
    pairs = sorted((c.value_mm, c.count) for c in got)
    assert (4.5, 9) in pairs and (6.0, 2) in pairs
    assert (61.0, 1) in pairs and (50.0, 1) in pairs
    assert all(c.value_mm != 1.6 for c in got), "t=1.6 is a thickness, not a diameter"


def test_the_callouts_bind_and_recover_the_scale(tmp_path):
    """Gate 1 of the spec, on the synthetic ring: the boundary binds the biggest diameter,
    the bore binds the next, and the scale they imply agrees."""
    cands, _n = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    callouts = loop_binding.parse_diameters(["Ø61", "Ø50", "9-Ø4.5"])
    res = loop_binding.bind_diameters(cands, callouts)
    assert res.bound, res.notes
    part = max(cands, key=lambda c: c.area_frac)
    assert res.boundary_id == part.id
    # 61 mm over ~600 px
    assert res.mm_per_px == pytest.approx(61.0 / 600.0, rel=0.04), res.notes
    assert any(n.startswith("scale_agrees") for n in res.notes), res.notes


def test_a_bore_cut_into_quadrants_stays_unbound_rather_than_binding_a_fragment(tmp_path):
    """The documented limit, pinned. Centrelines cut the bore into quadrants and no
    morphology separates a feature boundary from a construction line by width. The safe
    outcome is that Ø50 is REPORTED UNBOUND — never bound to a quadrant, which would put a
    wrong diameter on the part with full confidence."""
    cands, _n = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    res = loop_binding.bind_diameters(cands, loop_binding.parse_diameters(["Ø61", "Ø50"]))
    assert res.bound, res.notes
    assert all(b.callout.value_mm != 50.0 for b in res.bindings), res.bindings
    assert any(n.startswith("unbound=") and "50" in n for n in res.notes), res.notes


def test_nothing_binds_means_no_boundary_not_the_largest(tmp_path):
    """The contract. Ranking by area is how the refuted lane returned the bore; a lane
    that falls back to the largest candidate has reintroduced the defect."""
    cands, _n = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    assert cands
    res = loop_binding.bind_diameters(cands, [])
    assert not res.bound and res.boundary_id is None
    assert res.notes == ["no_diameter_callouts"]
    assert loop_binding.bind_diameters([], loop_binding.parse_diameters(["Ø61"])).boundary_id is None


def test_a_non_circular_page_does_not_bind_a_diameter(tmp_path):
    """A plate has no circle big enough to be the boundary, so Ø must not bind to it."""
    cands, _n = ink_loops.loop_candidates(_plate_sheet(tmp_path), dpi=200)
    res = loop_binding.bind_diameters(cands, loop_binding.parse_diameters(["Ø120"]))
    assert not res.bound, res.notes
    assert any("largest_circle_is_inner" in n or "no_circular_target" in n for n in res.notes)


def test_a_disagreeing_scale_is_recorded_not_averaged(tmp_path):
    cands, _n = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    # Ø61 anchors; a bore labelled 10 mm cannot also be true at that scale
    res = loop_binding.bind_diameters(cands, loop_binding.parse_diameters(["Ø61", "Ø10"]))
    assert res.bound
    assert any(n.startswith("unbound=") or n.startswith("scale_conflict") for n in res.notes), res.notes


# ── linear binding (spec §4 item 4) ─────────────────────────────────────────


def _dimensioned_plate(tmp_path: Path) -> Path:
    """A 600 x 400 px plate with its dimension rows where a sheet puts them, plus a
    SECOND view beside it so the lane has to choose between two real candidates."""
    page = _blank(1600, 1200)
    cv2.rectangle(page, (200, 200), (800, 600), 0, THIN)      # the part, 600 x 400 px
    cv2.rectangle(page, (1050, 300), (1350, 500), 0, THIN)    # a second view, 300 x 200
    out = tmp_path / "dim.png"
    cv2.imwrite(str(out), page)
    return out


def _linear(value, box, page_px=(1600, 1200)):
    from factory_kernel.dimension_binding import PositionedLinear

    w, h = page_px
    x0, y0, x1, y1 = box
    return PositionedLinear(value=value, bbox=(x0 / w, y0 / h, x1 / w, y1 / h), page=1)


def test_linear_callouts_bind_a_candidates_two_axes(tmp_path):
    """150 below the part and 90 beside it: the kernel's own band logic, with a loop
    candidate offered as the outline."""
    cands, notes = ink_loops.loop_candidates(_dimensioned_plate(tmp_path), dpi=200)
    assert cands, notes
    # 600 x 400 px at one scale is 150 x 100 mm — 90 would be a DIFFERENT scale, which
    # the consistency check rejects (and did, on the first draft of this test).
    linears = [_linear(150.0, (470, 640, 530, 670)), _linear(100.0, (140, 380, 180, 420))]
    extents = {e.candidate_id: e for e in loop_binding.bind_linears(cands, linears)}
    part = min(cands, key=lambda c: c.px_bbox[0])   # the left-hand rectangle
    e = extents[part.id]
    assert e.axes_bound == 2, e
    assert e.width_mm == 150.0 and e.height_mm == 100.0
    # 150 mm over ~600 px and 100 mm over ~400 px are the SAME scale — that is the check
    assert e.consistent, (e.skew, e.mm_per_px_x, e.mm_per_px_y)
    assert e.mm_per_px == pytest.approx(0.25, rel=0.06)


def test_the_two_axes_must_agree_on_one_scale(tmp_path):
    """A drawing is to one scale. Numbers that imply two different ones do not dimension
    that candidate, and the lane must not average them into a plausible answer."""
    cands, _n = ink_loops.loop_candidates(_dimensioned_plate(tmp_path), dpi=200)
    part = min(cands, key=lambda c: c.px_bbox[0])
    # 150 over 600 px = 0.25; 400 over 400 px = 1.0 — four times apart
    linears = [_linear(150.0, (470, 640, 530, 670)), _linear(400.0, (140, 380, 180, 420))]
    e = {x.candidate_id: x for x in loop_binding.bind_linears(cands, linears)}[part.id]
    assert e.axes_bound == 2 and not e.consistent, e
    res = loop_binding.choose_boundary(cands, [], linears)
    assert not res.bound
    assert any(n.startswith("axes_disagree=") for n in res.notes), res.notes


def test_choose_boundary_picks_the_candidate_those_numbers_dimension(tmp_path):
    """Two candidates on the page; only one is consistent with the printed numbers. This
    is what area ranking could never do."""
    cands, _n = ink_loops.loop_candidates(_dimensioned_plate(tmp_path), dpi=200)
    assert len(cands) >= 2, [c.as_record() for c in cands]
    part = min(cands, key=lambda c: c.px_bbox[0])
    linears = [_linear(150.0, (470, 640, 530, 670)), _linear(100.0, (140, 380, 180, 420))]
    res = loop_binding.choose_boundary(cands, [], linears)
    assert res.bound and res.boundary_id == part.id, res.notes
    assert res.mm_per_px == pytest.approx(0.25, rel=0.06)


def test_a_diameter_wins_over_a_linear_when_both_are_present(tmp_path):
    cands, _n = ink_loops.loop_candidates(_ring_sheet(tmp_path), dpi=200)
    res = loop_binding.choose_boundary(
        cands, loop_binding.parse_diameters(["Ø61"]), [_linear(999.0, (10, 10, 20, 20))]
    )
    assert res.bound
    assert any(n.startswith("anchor=") for n in res.notes), res.notes


def test_no_linear_evidence_still_means_no_boundary(tmp_path):
    cands, _n = ink_loops.loop_candidates(_dimensioned_plate(tmp_path), dpi=200)
    res = loop_binding.choose_boundary(cands, [], [])
    assert not res.bound
    assert any("no_candidate_with_two_axes" in n for n in res.notes), res.notes


def test_full_width_japanese_digits_are_read_as_numbers():
    r"""Measured on the corpus: a page's bare dimensions came back as ２０ and ｔ=３.0, and
    no `\d` anywhere in the pipeline matched them. NFKC at the parse fixes it."""
    lins = loop_binding.parse_linears(
        [{"text": "２０", "bbox": [10, 10, 40, 30]},
         {"text": "150", "bbox": [50, 10, 90, 30]},
         {"text": "ＡＬ", "bbox": [1, 1, 9, 9]}],
        (1000, 800),
    )
    assert sorted(l.value for l in lins) == [20.0, 150.0]
    dias = loop_binding.parse_diameters(["９-Ø４.５", "Ø６１"])
    assert sorted((d.value_mm, d.count) for d in dias) == [(4.5, 9), (61.0, 1)]


def test_parse_linears_takes_only_bare_numbers():
    lins = loop_binding.parse_linears(
        [{"text": "R64", "bbox": [0, 0, 9, 9]}, {"text": "t=2.3", "bbox": [0, 0, 9, 9]},
         {"text": "2-C5", "bbox": [0, 0, 9, 9]}, {"text": "90", "bbox": [0, 0, 9, 9]}],
        (100, 100),
    )
    assert [l.value for l in lins] == [90.0]


def test_a_wide_but_not_tall_frame_is_still_a_frame(tmp_path):
    """Measured on 182-260302: a quotation-form border spanning 0.839 x 0.934 slipped the
    both-axes guard by 0.011 and its interior swallowed the whole drawing, leaving one
    candidate at 0.776 of the page — a form border reported as the part. Bbox COVERAGE
    catches the same object without needing both axes to qualify separately."""
    w, h = 1400, 1100
    page = _blank(w, h)
    # 0.84 x 0.93 of the page: under MAX_SPAN_FRAC on width, over MAX_BBOX_FRAC on area
    cv2.rectangle(page, (110, 38), (1286, 1061), 0, THIN)
    cv2.rectangle(page, (500, 400), (800, 600), 0, THIN)   # the part, inside it
    out = tmp_path / "wideframe.png"
    cv2.imwrite(str(out), page)
    span_w, span_h = (1286 - 110) / w, (1061 - 38) / h
    assert span_w < ink_loops.MAX_SPAN_FRAC, "fixture must slip the both-axes rule"
    assert span_w * span_h > ink_loops.MAX_BBOX_FRAC, "and be caught by coverage"
    cands, notes = ink_loops.loop_candidates(out, dpi=200)
    assert any("rejected_frame=" in n for n in notes), notes
    assert all(c.area_frac < 0.5 for c in cands), [c.area_frac for c in cands]


def test_a_ruled_table_is_not_filled_but_a_lone_rectangle_is(tmp_path):
    """Filling every enclosed region turns a form's table into solid mass — measured on
    182-260302, 305 cells, and the part joined that mass through its dimension lines. A
    cell is a RECTANGLE whose ruled edges are SHARED with its neighbours, because one line
    draws a whole row; a part interior lines up with nothing."""
    page = _blank(1400, 1100)
    # a 4 x 3 ruled table, top-left
    for i in range(5):
        cv2.line(page, (100, 100 + i * 60), (700, 100 + i * 60), 0, THIN)
    for j in range(5):
        cv2.line(page, (100 + j * 150, 100), (100 + j * 150, 340), 0, THIN)
    # a lone part, well away from it
    cv2.rectangle(page, (900, 600), (1250, 900), 0, THIN)
    out = tmp_path / "table.png"
    cv2.imwrite(str(out), page)

    cands, notes = ink_loops.loop_candidates(out, dpi=200)
    assert any("table_cells_skipped=" in n for n in notes), notes
    skipped = int(next(n for n in notes if "table_cells_skipped=" in n).split("=")[1])
    assert skipped >= 8, notes  # the interior cells of the grid

    # the lone rectangle survives as a candidate and was NOT mistaken for a cell
    part = max(cands, key=lambda c: c.area_frac)
    x0, y0, x1, y1 = part.px_bbox
    assert abs((x1 - x0) - 350) <= 14 and abs((y1 - y0) - 300) <= 14, part.px_bbox


def test_the_table_guard_leaves_a_hole_pattern_alone(tmp_path):
    """The rule keys on rectangles sharing ruled edges, so a repeated CIRCULAR feature —
    the thing a size or count rule would confuse with a grid — is untouched."""
    page = _blank(1400, 1100)
    cv2.rectangle(page, (300, 250), (1100, 850), 0, THIN)
    for r in range(3):
        for c in range(4):
            cv2.circle(page, (420 + c * 190, 380 + r * 180), 40, 0, THIN)
    out = tmp_path / "holes.png"
    cv2.imwrite(str(out), page)
    cands, notes = ink_loops.loop_candidates(out, dpi=200)
    part = max(cands, key=lambda c: c.area_frac)
    x0, y0, x1, y1 = part.px_bbox
    assert abs((x1 - x0) - 800) <= 14 and abs((y1 - y0) - 600) <= 14, part.px_bbox
    assert len(part.inner_regions) >= 10, len(part.inner_regions)


def test_the_table_guard_switch_is_registered():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_INK_LOOP_TABLE_GUARD" in ALLOWED_SWITCHES
    assert ink_loops.table_guard_enabled() is True


# ── multi-level candidates ──────────────────────────────────────────────────


def _nested_sheet(tmp_path: Path) -> Path:
    """182's shape: a form border, a drawing panel inside it, and the PART inside that.
    Global filling answers at one level, so the part is swallowed twice over."""
    page = _blank(1600, 1200)
    cv2.rectangle(page, (40, 30), (1560, 1170), 0, THIN)      # form border
    cv2.rectangle(page, (80, 300), (1520, 1130), 0, THIN)     # drawing panel
    cv2.rectangle(page, (500, 500), (1100, 900), 0, THIN)     # the part, 600 x 400
    cv2.circle(page, (800, 700), 60, 0, THIN)                 # a bore in it
    for cx in (620, 980):                                      # and two holes
        cv2.circle(page, (cx, 590), 26, 0, THIN)
    out = tmp_path / "nested.png"
    cv2.imwrite(str(out), page)
    return out


def test_the_part_inside_two_containers_is_a_candidate(tmp_path):
    """The whole reason this exists. Measured on 182: frame, then panel, each swallowed
    the part when filled globally, and three guards could not reach it."""
    cands, notes = ink_loops.loop_candidates(_nested_sheet(tmp_path), dpi=200)
    assert cands, notes
    assert max(c.level for c in cands) >= 1, notes

    def is_part(c):
        x0, y0, x1, y1 = c.px_bbox
        return abs((x1 - x0) - 600) <= 20 and abs((y1 - y0) - 400) <= 20

    part = next((c for c in cands if is_part(c)), None)
    assert part is not None, [c.as_record() for c in cands]
    assert part.level >= 1 and part.parent, part.as_record()
    # its bore and two holes came with it
    assert len(part.inner_regions) >= 3, [r.enclosing_d_px for r in part.inner_regions]


def test_a_deep_candidate_reports_page_coordinates_not_crop_coordinates(tmp_path):
    """Coordinate remapping is where this kind of change goes wrong: a polygon relative to
    a crop would silently corrupt every downstream mask and binding."""
    page_png = _nested_sheet(tmp_path)
    cands, _n = ink_loops.loop_candidates(page_png, dpi=200)
    part = next(
        c for c in cands
        if abs((c.px_bbox[2] - c.px_bbox[0]) - 600) <= 20 and c.level >= 1
    )
    # the part was drawn at (500, 500)-(1100, 900) on the PAGE
    assert abs(part.px_bbox[0] - 500) <= 20 and abs(part.px_bbox[1] - 500) <= 20, part.px_bbox
    assert part.page_px == (1600, 1200)
    # normalised coordinates agree with the pixel box on the same page
    assert part.bbox[0] == pytest.approx(part.px_bbox[0] / 1600, abs=0.002)
    assert part.bbox[3] == pytest.approx(part.px_bbox[3] / 1200, abs=0.002)
    assert all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in part.polygon)


def test_the_same_region_found_twice_is_deduped_to_the_deeper_one(tmp_path):
    cands, notes = ink_loops.loop_candidates(_nested_sheet(tmp_path), dpi=200)
    seen = []
    for c in cands:
        for k in seen:
            assert ink_loops._poly_iou(c, k) < ink_loops.DEDUPE_IOU, (c.id, k.id)
        seen.append(c)


def test_recursion_is_bounded_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("FACTORY_INK_LOOP_MAX_LEVEL", "0")
    import importlib

    importlib.reload(ink_loops)
    try:
        cands, notes = ink_loops.loop_candidates(_nested_sheet(tmp_path), dpi=200)
        assert all(c.level == 0 for c in cands), [c.level for c in cands]
    finally:
        monkeypatch.delenv("FACTORY_INK_LOOP_MAX_LEVEL", raising=False)
        importlib.reload(ink_loops)


def test_level_is_recorded_but_is_not_a_rank(tmp_path):
    """A plate on a bare sheet is level 0; the same plate on a form is level 2. Binding
    decides, so an unbound candidate is not a part at ANY level."""
    cands, _n = ink_loops.loop_candidates(_nested_sheet(tmp_path), dpi=200)
    assert {"level", "parent"} <= set(cands[0].as_record())
    res = loop_binding.choose_boundary(cands, [], [])
    assert not res.bound, res.notes


def test_the_level_switch_is_registered():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_INK_LOOP_MAX_LEVEL" in ALLOWED_SWITCHES
