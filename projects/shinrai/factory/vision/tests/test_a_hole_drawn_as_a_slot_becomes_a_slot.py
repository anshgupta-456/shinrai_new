"""A hole the page draws as a slot becomes a slot; a round one stays round.

MEASURED 2026-10-21 on a customer sheet: three M12 holes along the top, three vertical
slots (12 wide, 17 long) along the bottom. The reader had the right positions and made all six
round, because the OCR carried the slot callout as a bare `3-12`.

The synthetic sheet below reproduces the symbol that defeated fitting the ring itself: every
hole is crossed by long centre lines, and each slot has its own end-centre lines across it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
from engineering_parser import geometry_cv  # noqa: E402
from engineering_parser.slot_symbols import fit_hole_symbols  # noqa: E402
from types import SimpleNamespace  # noqa: E402

PX_PER_MM = 5.0
PLATE_MM = (280.0, 50.0)
PLATE_PX0 = (150, 250)                     # top-left of the plate on the page


def _px(x_mm: float, y_mm: float) -> tuple[int, int]:
    """Plate frame (origin bottom-left, y up) -> page pixels."""
    return (int(round(PLATE_PX0[0] + x_mm * PX_PER_MM)),
            int(round(PLATE_PX0[1] + (PLATE_MM[1] - y_mm) * PX_PER_MM)))


def _obround(img, cx: int, cy: int, w_mm: float, l_mm: float) -> None:
    """A vertical obround: two straight sides and two half circles."""
    r = int(round(w_mm / 2 * PX_PER_MM))
    half = int(round((l_mm - w_mm) / 2 * PX_PER_MM))
    cv2.line(img, (cx - r, cy - half), (cx - r, cy + half), 0, 2)
    cv2.line(img, (cx + r, cy - half), (cx + r, cy + half), 0, 2)
    cv2.ellipse(img, (cx, cy - half), (r, r), 0, 180, 360, 0, 2)
    cv2.ellipse(img, (cx, cy + half), (r, r), 0, 0, 180, 0, 2)


def _sheet(tmp_path: Path, *, slots_on_bottom: bool = True) -> Path:
    page = np.full((700, 1700), 255, dtype=np.uint8)
    x0, y0 = PLATE_PX0
    cv2.rectangle(page, (x0, y0), (x0 + int(PLATE_MM[0] * PX_PER_MM), y0 + int(PLATE_MM[1] * PX_PER_MM)), 0, 5)
    for x in (10, 140, 270):
        cx, cy = _px(x, 35)                                 # round, top row
        cv2.circle(page, (cx, cy), int(6 * PX_PER_MM), 0, 2)
        sx, sy = _px(x, 15)                                 # bottom row
        if slots_on_bottom:
            _obround(page, sx, sy, 12.0, 17.0)
        else:
            cv2.circle(page, (sx, sy), int(6 * PX_PER_MM), 0, 2)
    for x in (10, 140, 270):                                 # the long vertical centre lines
        cx, _ = _px(x, 0)
        cv2.line(page, (cx, 200), (cx, 560), 0, 1)
    for y in (15, 35):                                       # and the long horizontal ones
        _, cy = _px(0, y)
        cv2.line(page, (100, cy), (1600, cy), 0, 1)
    for x in (10, 140, 270):                                 # a slot's end-centre lines
        cx, cy = _px(x, 15)
        cv2.line(page, (cx - 50, cy - 20), (cx + 50, cy - 20), 0, 1)
        cv2.line(page, (cx - 50, cy + 20), (cx + 50, cy + 20), 0, 1)
    out = tmp_path / "sheet.png"
    cv2.imwrite(str(out), page)
    return out


def _exact_plate(monkeypatch) -> None:
    """Pin the plate outline to the one drawn. Finding it is `detect_part_outline`'s job and
    is tested elsewhere; this file tests what the lane does with it."""
    x0, y0 = PLATE_PX0
    box = (float(x0), float(y0), x0 + PLATE_MM[0] * PX_PER_MM, y0 + PLATE_MM[1] * PX_PER_MM)
    monkeypatch.setattr(
        geometry_cv, "detect_part_outline",
        lambda *a, **k: (SimpleNamespace(px_bbox=box), 0, []),
    )


def _ir() -> dict:
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": 12.0, "position_source": "chain_grid"}
        for i, (x, y) in enumerate([(10, 15), (140, 15), (270, 15), (10, 35), (140, 35), (270, 35)], start=1)
    ]
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": PLATE_MM[0], "height": PLATE_MM[1]}],
        "features": holes, "dimensions": [], "clarify": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0}],
        "metadata": {},
    }


def test_the_bottom_row_becomes_vertical_slots_and_the_top_row_stays_round(tmp_path, monkeypatch) -> None:
    _exact_plate(monkeypatch)
    out = FP._apply_slot_symbols(_ir(), image_path=_sheet(tmp_path))
    by_id = {f["id"]: f for f in out["features"]}
    for hid in ("h1", "h2", "h3"):
        f = by_id[hid]
        assert f["kind"] == "feature" and f["feature_type"] == "slot", f
        assert f["params"]["width"] == 12.0 and f["params"]["angle"] == 90.0
        assert f["params"]["length"] == pytest.approx(17.0, abs=1.0)
        assert f["center"] in ([10, 15], [140, 15], [270, 15]), "the centre stays the chain's"
    for hid in ("h4", "h5", "h6"):
        assert by_id[hid]["kind"] == "hole", by_id[hid]
    rec = out["metadata"]["slots_from_ink"]
    assert rec["count"] == 3 and len({s["length"] for s in rec["slots"]}) == 1


def test_slots_of_one_width_share_one_whole_millimetre_length(tmp_path, monkeypatch) -> None:
    _exact_plate(monkeypatch)
    out = FP._apply_slot_symbols(_ir(), image_path=_sheet(tmp_path))
    lengths = {f["params"]["length"] for f in out["features"] if f.get("feature_type") == "slot"}
    assert len(lengths) == 1 and float(next(iter(lengths))).is_integer()


def test_a_sheet_of_round_holes_is_left_alone(tmp_path, monkeypatch) -> None:
    _exact_plate(monkeypatch)
    ir = _ir()
    out = FP._apply_slot_symbols(ir, image_path=_sheet(tmp_path, slots_on_bottom=False))
    assert out is ir, "nothing was a slot, so nothing may change"


def test_the_switch_turns_it_off(tmp_path, monkeypatch) -> None:
    _exact_plate(monkeypatch)
    monkeypatch.setenv("FACTORY_SLOT_SYMBOLS", "0")
    ir = _ir()
    assert FP._apply_slot_symbols(ir, image_path=_sheet(tmp_path)) is ir


def test_it_stands_down_without_a_page_or_a_plain_plate(tmp_path) -> None:
    ir = _ir()
    assert FP._apply_slot_symbols(ir, image_path=None) is ir
    assert FP._apply_slot_symbols(ir, image_path=tmp_path / "missing.png") is ir
    two = _ir()
    two["entities"].append({"kind": "rect", "id": "p2", "corner": [400, 0], "width": 10.0, "height": 10.0})
    assert FP._apply_slot_symbols(two, image_path=_sheet(tmp_path)) is two


def test_a_hole_the_ink_does_not_show_is_not_judged(tmp_path) -> None:
    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), np.full((700, 1700), 255, dtype=np.uint8))
    fits = fit_hole_symbols(
        blank, plate_bbox_px=(150, 250, 1550, 500), plate_mm=PLATE_MM,
        holes=[("h1", 10.0, 15.0, 12.0)],
    )
    assert fits == {}, "neither circle nor slot fits a blank page, so there is no verdict"


def test_a_fragmentary_contour_falls_back_to_the_hole_pattern(tmp_path, monkeypatch) -> None:
    # A contour that found only a fragment of the plate gives 2.3 px/mm across and 2.0 up: it is
    # not believed. The six holes' own pattern is then matched on the page instead, and the slots
    # are still found -- this is what lets a thin strip, whose contour is lost among its dimension
    # lines, be judged at all.
    monkeypatch.setattr(
        geometry_cv, "detect_part_outline",
        lambda *a, **k: (SimpleNamespace(px_bbox=(851.0, 326.0, 1500.0, 425.0)), 0, []),
    )
    out = FP._apply_slot_symbols(_ir(), image_path=_sheet(tmp_path))
    slots = [f for f in out["features"] if f.get("feature_type") == "slot"]
    assert len(slots) == 3 and out["metadata"]["slots_from_ink"]["count"] == 3


def test_a_page_with_nothing_to_match_is_not_judged(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        geometry_cv, "detect_part_outline",
        lambda *a, **k: (SimpleNamespace(px_bbox=(851.0, 326.0, 1500.0, 425.0)), 0, []),
    )
    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), np.full((700, 1700), 255, dtype=np.uint8))
    ir = _ir()
    assert FP._apply_slot_symbols(ir, image_path=blank) is ir
