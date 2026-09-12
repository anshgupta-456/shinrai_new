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
