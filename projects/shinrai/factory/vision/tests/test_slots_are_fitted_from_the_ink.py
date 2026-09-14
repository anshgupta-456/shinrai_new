"""`3-Φ12長穴` gives the count and the width; the ink gives the length.

MEASURED 2026-09-12 on 074-NAM. Its three slots are called out `3-Φ12長穴` — three of
them, twelve wide — and no length appears anywhere in the callout, so the sheet alone can
only ever make round Ø12 holes. That is what shipped, with a `slot_length_note` beside it
saying so.

The length is on the page, drawn. Measuring it is the hard part: every hole on these
sheets has a dash-dot centreline through it on both axes and often a leader landing on
it, so contour tracing fragments the shape, flood fill from the centre leaks out along
the centreline arms, and ray casting hits the dashes before the ring. What a centreline
cannot do is EXTEND the region the ring encloses — it only cuts it into quadrants — so
the union of the quadrants touching the centre is the inside of the ring, and that is
what `measure_drawn_extent` returns.

Two rules make the reading safe, and both are tested here:

  * a measurement is believed only when its SHORT axis agrees with the width the sheet
    STATES. Where a leader lands on a hole the region swallows it and the short axis
    comes back a fifth too wide -- on the real sheet that is exactly what happens to the
    third slot, and its reading is dropped;
  * which holes ARE slots is settled by the callout's COUNT, not by how many measured
    cleanly: the elongated ones, then their row-mates, because one callout naming three
    alike features means the three on that line.

The length is calibrated against the width: the enclosed region reads short by the line
width on BOTH axes, and the short axis has a known true value, so the same shortfall
corrects the long one.
"""
from __future__ import annotations

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from engineering_parser.cv_live import fit_slots_from_ink  # noqa: E402
from engineering_parser.geometry_cv import (  # noqa: E402
    CVGeometry,
    PartOutline,
    measure_drawn_extent,
    measure_drawn_oriented,
)

W_MM, H_MM = 300.0, 50.0
PX = 6.0                                     # pixels per mm
X0, Y0 = 120, 90                             # the part's origin on the "page"
SLOT_ROW, HOLE_ROW = 15.0, 38.0
COLS = [30.0, 150.0, 270.0]
WIDTH, LENGTH = 12.0, 17.0
OCR = "PLATE 300 x 50 t16\n3-M12\n3-Φ12長穴 (3 x Φ12 Long Hole)\n"


def _page(tmp: Path, *, leader_on_last: bool = True) -> Path:
    """A strip with three vertical slots and three round holes, every one of them
    crossed by the dash-dot centrelines a real sheet draws — and a leader line landing
    on the last slot, as the customer sheet has."""
    w = int(X0 * 2 + W_MM * PX)
    h = int(Y0 * 2 + H_MM * PX)
    img = np.full((h, w), 255, np.uint8)

    def px(xm, ym):
        return int(X0 + xm * PX), int(Y0 + (H_MM - ym) * PX)

    cv2.rectangle(img, px(0, 0), px(W_MM, H_MM), 0, 2)          # the plate
    for xm in COLS:
        for ym, is_slot in ((SLOT_ROW, True), (HOLE_ROW, False)):
            cx, cy = px(xm, ym)
            r = int(WIDTH / 2 * PX)
            if is_slot:
                off = int((LENGTH - WIDTH) / 2 * PX)
                cv2.line(img, (cx - r, cy - off), (cx - r, cy + off), 0, 2)
                cv2.line(img, (cx + r, cy - off), (cx + r, cy + off), 0, 2)
                cv2.ellipse(img, (cx, cy - off), (r, r), 0, 180, 360, 0, 2)
                cv2.ellipse(img, (cx, cy + off), (r, r), 0, 0, 180, 0, 2)
            else:
                cv2.circle(img, (cx, cy), r, 0, 2)
            cv2.line(img, (cx, cy - 3 * r), (cx, cy + 3 * r), 0, 1)   # centrelines
            cv2.line(img, (cx - 3 * r, cy), (cx + 3 * r, cy), 0, 1)
    if leader_on_last:
        cx, cy = px(COLS[-1], SLOT_ROW)
        cv2.line(img, (cx, cy), (cx + 140, cy - 90), 0, 2)
    out = tmp / "strip.png"
    cv2.imwrite(str(out), img)
    return out


def _outline() -> PartOutline:
    x1, y1 = X0 + W_MM * PX, Y0 + H_MM * PX
    return PartOutline(points=[], bbox=(0, 0, 1, 1), area_frac=0.3,
                       is_rectangular=True, corner_count=4,
                       px_bbox=(float(X0), float(Y0), float(x1), float(y1)))


def _ir():
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W_MM, "height": H_MM}],
        "features": [
            {"kind": "hole", "id": f"s{i}", "center": [x, SLOT_ROW], "diameter": WIDTH}
            for i, x in enumerate(COLS)
        ] + [
            {"kind": "hole", "id": f"h{i}", "center": [x, HOLE_ROW], "diameter": WIDTH}
            for i, x in enumerate(COLS)
        ],
        "dimensions": [], "ops": [{"kind": "extrude", "profile": "plate", "height": 16.0}],
        "metadata": {},
    }


def _fit(page):
    return fit_slots_from_ink(
        _ir(), CVGeometry(available=True, outline=_outline(), holes=[]),
        ocr_text=OCR, image_path=page, w_mm=W_MM, h_mm=H_MM,
    )


# ── the measurement ────────────────────────────────────────────────────────────────

def test_a_slot_measures_longer_than_it_is_wide(tmp_path: Path) -> None:
    page = _page(tmp_path, leader_on_last=False)
    got = measure_drawn_extent(page, _outline(), part_mm=(W_MM, H_MM),
                               centre_mm=(COLS[0], SLOT_ROW), width_mm=WIDTH)
    assert got is not None
    w_, h_ = got
    assert h_ > w_ * 1.25, (w_, h_)


def test_a_round_hole_measures_round_despite_its_centrelines(tmp_path: Path) -> None:
    page = _page(tmp_path, leader_on_last=False)
    got = measure_drawn_extent(page, _outline(), part_mm=(W_MM, H_MM),
                               centre_mm=(COLS[0], HOLE_ROW), width_mm=WIDTH)
    assert got is not None
    w_, h_ = got
    assert max(w_, h_) / min(w_, h_) < 1.25, (w_, h_)


# ── the fit ────────────────────────────────────────────────────────────────────────

def test_the_three_slots_become_slots_and_the_three_holes_do_not(tmp_path: Path) -> None:
    out, notes = _fit(_page(tmp_path))
    slots = [f for f in out["features"] if f.get("kind") == "feature"]
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(slots) == 3 and len(holes) == 3, (len(slots), len(holes))
    assert {f["id"] for f in slots} == {"s0", "s1", "s2"}
    assert notes and notes[0].startswith("slot_fit=3@12")


def test_the_slot_carries_what_the_emitters_need(tmp_path: Path) -> None:
    out, _ = _fit(_page(tmp_path))
    slot = next(f for f in out["features"] if f.get("kind") == "feature")
    assert slot["feature_type"] == "slot"
    p = slot["params"]
    assert p["width"] == WIDTH, "the width is the sheet's, not a measurement"
    assert p["angle"] == 90.0, "these slots run up the plate, not across it"
    assert LENGTH - 1.5 <= p["length"] <= LENGTH + 1.5, p["length"]


def test_the_leader_line_does_not_shorten_the_set(tmp_path: Path) -> None:
    """The real sheet's third slot has the callout leader landing on it, so its own
    reading is discarded -- and the callout count brings it in as a row-mate anyway."""
    out, _ = _fit(_page(tmp_path, leader_on_last=True))
    assert len([f for f in out["features"] if f.get("kind") == "feature"]) == 3


def test_a_sheet_that_states_no_slots_is_left_alone(tmp_path: Path) -> None:
    page = _page(tmp_path)
    ir = _ir()
    out, notes = fit_slots_from_ink(
        ir, CVGeometry(available=True, outline=_outline(), holes=[]),
        ocr_text="PLATE 300 x 50 t16 6-M12", image_path=page, w_mm=W_MM, h_mm=H_MM,
    )
    assert notes == [] and out is ir


def test_without_an_outline_nothing_is_fitted(tmp_path: Path) -> None:
    page = _page(tmp_path)
    ir = _ir()
    out, notes = fit_slots_from_ink(
        ir, CVGeometry(available=True, outline=None, holes=[]),
        ocr_text=OCR, image_path=page, w_mm=W_MM, h_mm=H_MM,
    )
    assert notes == [] and out is ir


# ── which way it runs ──────────────────────────────────────────────────────────────

def _angled_page(tmp: Path, angle_deg: float, *, width: float = 14.0,
                 length: float = 40.0) -> tuple[Path, PartOutline]:
    """One slot at an arbitrary angle, with the centrelines a real sheet draws."""
    import math
    w = int(X0 * 2 + W_MM * PX)
    h = int(Y0 * 2 + H_MM * PX)
    img = np.full((h, w), 255, np.uint8)

    def px(xm, ym):
        return int(X0 + xm * PX), int(Y0 + (H_MM - ym) * PX)

    cv2.rectangle(img, px(0, 0), px(W_MM, H_MM), 0, 2)
    cx, cy = px(150.0, 25.0)
    r, half = width / 2 * PX, (length - width) / 2 * PX
    a = math.radians(angle_deg)
    dx, dy = math.cos(a) * half, -math.sin(a) * half   # image rows grow downward
    nx, ny = -math.sin(a) * r, -math.cos(a) * r
    for s in (1, -1):
        cv2.line(img, (int(cx - dx + s * nx), int(cy - dy + s * ny)),
                 (int(cx + dx + s * nx), int(cy + dy + s * ny)), 0, 2)
    cv2.ellipse(img, (int(cx + dx), int(cy + dy)), (int(r), int(r)), -angle_deg, -90, 90, 0, 2)
    cv2.ellipse(img, (int(cx - dx), int(cy - dy)), (int(r), int(r)), -angle_deg, 90, 270, 0, 2)
    cv2.line(img, (cx, cy - int(3 * r)), (cx, cy + int(3 * r)), 0, 1)
    cv2.line(img, (cx - int(3 * r), cy), (cx + int(3 * r), cy), 0, 1)
    out = tmp / f"slot{int(angle_deg)}.png"
    cv2.imwrite(str(out), img)
    return out, _outline()


@pytest.mark.parametrize("drawn", [0.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 135.0, 160.0])
def test_a_slot_runs_the_way_it_is_drawn(tmp_path: Path, drawn: float) -> None:
    """DECIDING ONLY WHETHER IT IS TALLER THAN IT IS WIDE CAN SAY 0 OR 90 AND NOTHING
    ELSE, so a slot at any other angle was modelled across the wrong axis and cut in the
    wrong place. The smallest rectangle containing the region the ring encloses carries
    the direction as well as the size."""
    page, outline = _angled_page(tmp_path, drawn)
    got = measure_drawn_oriented(page, outline, part_mm=(W_MM, H_MM),
                                 centre_mm=(150.0, 25.0), width_mm=14.0)
    assert got is not None
    short, long_, angle = got
    assert long_ > short, (short, long_)
    off = min(abs(angle - drawn), 180.0 - abs(angle - drawn))
    assert off <= 2.0, (drawn, angle, off)


def test_the_angle_is_an_axis_not_a_direction(tmp_path: Path) -> None:
    """A slot has no head or tail: drawn at 20 and at 200 it is the same cut."""
    a = measure_drawn_oriented(*_angled_page(tmp_path, 20.0), part_mm=(W_MM, H_MM),
                               centre_mm=(150.0, 25.0), width_mm=14.0)
    assert 0.0 <= a[2] < 180.0


def test_the_size_is_the_same_measurement(tmp_path: Path) -> None:
    """`measure_drawn_extent` and `measure_drawn_oriented` read ONE region. For a slot
    square to the page the oriented short/long are the axis-aligned width/height."""
    page = _page(tmp_path, leader_on_last=False)
    ext = measure_drawn_extent(page, _outline(), part_mm=(W_MM, H_MM),
                               centre_mm=(COLS[0], SLOT_ROW), width_mm=WIDTH)
    ori = measure_drawn_oriented(page, _outline(), part_mm=(W_MM, H_MM),
                                 centre_mm=(COLS[0], SLOT_ROW), width_mm=WIDTH)
    assert ext is not None and ori is not None
    assert min(ext) == pytest.approx(ori[0], abs=0.6)
    assert max(ext) == pytest.approx(ori[1], abs=0.6)


def test_an_undirected_mean_does_not_average_to_perpendicular() -> None:
    """179 and 1 are two degrees apart. Averaging the NUMBERS gives 90 -- square to
    both -- which would turn a row of near-horizontal slots on its side."""
    from engineering_parser.cv_live import _mean_axis_deg

    got = _mean_axis_deg([179.0, 1.0])
    assert min(abs(got - 0.0), 180.0 - abs(got - 0.0)) <= 1.0, got
    assert _mean_axis_deg([90.0, 90.0, 90.0]) == pytest.approx(90.0, abs=0.1)
    assert _mean_axis_deg([]) == 0.0


def test_a_row_is_a_row_however_its_slots_point() -> None:
    """Row-mates come from how the features are LAID OUT, not which way each points."""
    from engineering_parser.cv_live import _shared_axis

    across = [{"center": [10.0, 16.0]}, {"center": [150.0, 16.0]}, {"center": [290.0, 16.0]}]
    down = [{"center": [10.0, 16.0]}, {"center": [10.0, 90.0]}, {"center": [10.0, 160.0]}]
    assert _shared_axis(across) == 1, "they share their y"
    assert _shared_axis(down) == 0, "they share their x"


# ── a slot the sheet sized by its width alone ──────────────────────────────────────

def test_a_quadrant_touches_the_centre_but_the_cell_next_door_does_not(tmp_path: Path) -> None:
    """MEASURED 2026-09-13 on 590-260625-9253-MH. Its slot's two `12.0` extension lines
    enclose a channel that sits ON the slot's top edge, and the old bound -- any cell
    whose bbox comes within 0.55 of a feature-width -- admitted it, by one pixel. The
    24 x 12 obround then measured 23 x 25, contradicted the sheet's width, and was
    refused. A quadrant cut by a centreline has a CORNER at the centre; the cell next
    door is half a feature-width away, because the feature's own boundary is between
    them."""
    w = int(X0 * 2 + W_MM * PX)
    h = int(Y0 * 2 + H_MM * PX)
    img = np.full((h, w), 255, np.uint8)

    def px(xm, ym):
        return int(X0 + xm * PX), int(Y0 + (H_MM - ym) * PX)

    cv2.rectangle(img, px(0, 0), px(W_MM, H_MM), 0, 2)
    cx, cy = px(COLS[1], SLOT_ROW)
    r = int(WIDTH / 2 * PX)
    off = int((LENGTH - WIDTH) / 2 * PX)
    # the slot, drawn across the plate
    cv2.line(img, (cx - off, cy - r), (cx + off, cy - r), 0, 2)
    cv2.line(img, (cx - off, cy + r), (cx + off, cy + r), 0, 2)
    cv2.ellipse(img, (cx - off, cy), (r, r), 0, 90, 270, 0, 2)
    cv2.ellipse(img, (cx + off, cy), (r, r), 0, -90, 90, 0, 2)
    # two extension lines rising from its top edge to a dimension line above: a closed
    # cell, exactly the width of the slot's straight section, sitting on its edge
    top = cy - r
    cv2.line(img, (cx - off, top), (cx - off, top - 90), 0, 2)
    cv2.line(img, (cx + off, top), (cx + off, top - 90), 0, 2)
    cv2.line(img, (cx - off, top - 90), (cx + off, top - 90), 0, 2)
    page = tmp_path / "ext.png"
    cv2.imwrite(str(page), img)

    got = measure_drawn_oriented(page, _outline(), part_mm=(W_MM, H_MM),
                                 centre_mm=(COLS[1], SLOT_ROW), width_mm=WIDTH)
    assert got is not None
    short, long_, angle = got
    assert abs(short - WIDTH) <= WIDTH * 0.25, (short, "the channel was counted in")
    assert long_ > short, (short, long_)
    assert min(abs(angle - 0.0), 180.0 - abs(angle - 0.0)) <= 2.0, angle


def test_a_slot_sized_by_width_alone_gets_its_length_from_the_ink(tmp_path: Path) -> None:
    """`Slot Width: 12` with no length is how a drawing dimensions an obround by its
    width and the distance between its arc centres. The kernel models it as long as it
    is wide and marks `slot_length_unread`; the ink supplies the rest."""
    from engineering_parser.cv_live import measure_unread_slot_lengths

    page = _page(tmp_path, leader_on_last=False)
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W_MM, "height": H_MM}],
        "features": [{"kind": "feature", "id": "s1", "feature_type": "slot",
                      "center": [COLS[0], SLOT_ROW],
                      "params": {"length": WIDTH, "width": WIDTH, "angle": 0.0},
                      "position_source": "midline_default"}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 16.0}],
        "metadata": {"slot_length_unread": 1},
    }
    out, notes = measure_unread_slot_lengths(
        ir, CVGeometry(available=True, outline=_outline(), holes=[]),
        image_path=page, w_mm=W_MM, h_mm=H_MM,
    )
    p = out["features"][0]["params"]
    assert LENGTH - 1.5 <= p["length"] <= LENGTH + 1.5, p["length"]
    assert p["width"] == WIDTH, "the width stays the sheet's"
    assert p["angle"] == 90.0, "these slots run up the plate"
    assert "slot_length_unread" not in out["metadata"], "the note comes down with the reading"
    assert any(n.startswith("slot_len_from_ink=") for n in notes), notes


def test_a_slot_the_sheet_measured_is_left_alone(tmp_path: Path) -> None:
    """Only the unread ones. A slot already longer than it is wide was stated."""
    from engineering_parser.cv_live import measure_unread_slot_lengths

    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W_MM, "height": H_MM}],
        "features": [{"kind": "feature", "id": "s1", "feature_type": "slot",
                      "center": [COLS[0], SLOT_ROW],
                      "params": {"length": 30.0, "width": WIDTH, "angle": 0.0}}],
        "ops": [], "metadata": {},
    }
    out, notes = measure_unread_slot_lengths(
        ir, CVGeometry(available=True, outline=_outline(), holes=[]),
        image_path=_page(tmp_path), w_mm=W_MM, h_mm=H_MM,
    )
    assert out is ir and notes == []


def test_the_centre_window_is_bounded_by_two_real_drawings() -> None:
    """MEASURED 2026-09-13 by sweeping the value against both sheets that have slots.

    Below ~0.42 a quadrant of 074-NAM's third slot stops further from the centre than
    the bound allows -- a ring fitted to an elongated slot sits off its true centre --
    and the slot collapses to one quadrant. At 0.55 the channel between 590-MH's two
    extension lines is admitted and a 24 x 12 obround measures 23 x 25. The setting has
    to sit between two failures found on real drawings, not at one end of the range.
    """
    from engineering_parser.geometry_cv import CENTRE_TOUCH_FRAC

    assert 0.45 <= CENTRE_TOUCH_FRAC <= 0.52, CENTRE_TOUCH_FRAC
