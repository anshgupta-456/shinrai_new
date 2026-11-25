"""A column placed by CENTRING goes to the printed distance the drawn holes actually sit at.

MEASURED 2026-10-21 on a a strip with four holes: the layout from the sheet's pitch centred
the column on the plate (x = 15) while the drawing prints ``9`` between the edge and the holes and
draws them there. Which printed number it is cannot be told from the text; the page can tell.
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

S = 2.05
W, H = 30.0, 500.0
YS = [10.0, 170.0, 330.0, 490.0]
X0, Y_BOTTOM = 420, 1250
TEXT = "SS2.3t 4-φ7 500 160 10 30 9"


def _px(x, y):
    return int(round(X0 + S * x)), int(round(Y_BOTTOM - S * y))


def _sheet(tmp_path: Path, hole_x: float) -> Path:
    page = np.full((1400, 1000), 255, dtype=np.uint8)
    x0, y0 = _px(0, 0)
    x1, y1 = _px(W, H)
    cv2.rectangle(page, (x0, y1), (x1, y0), 0, 2)
    for y in YS:
        cx, cy = _px(hole_x, y)
        cv2.circle(page, (cx, cy), int(3.5 * S), 0, 2)
        cv2.line(page, (cx - 14, cy), (cx + 14, cy), 0, 1)
        cv2.line(page, (cx, cy - 14), (cx, cy + 14), 0, 1)
    cx, _ = _px(hole_x, 0)                                     # the dash-dot centre line through the column
    top, bottom = _px(0, YS[-1] + 30)[1], _px(0, YS[0] - 30)[1]
    for y in range(top, bottom, 22):
        cv2.line(page, (cx, y), (cx, min(y + 14, bottom)), 0, 1)
    dim_x = x0 - 140                                           # the dimension line and its arrowheads
    cv2.line(page, (dim_x, _px(0, YS[0])[1]), (dim_x, _px(0, YS[-1])[1]), 0, 1)
    for y in YS:
        _, ay = _px(0, y)
        cv2.line(page, (dim_x - 12, ay), (dim_x + 12, ay), 0, 1)
        cv2.fillPoly(page, [np.array([[dim_x, ay], [dim_x - 5, ay - 12], [dim_x + 5, ay - 12]])], 0)
    out = tmp_path / "strip.png"
    cv2.imwrite(str(out), page)
    return out


def _ir(x: float = 15.0, source: str = "pitch_centred") -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": W, "height": H}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": 7.0, "position_source": source}
                     for i, y in enumerate(YS)],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.3, "op": "add"}],
    }


def test_the_column_moves_to_the_printed_distance_the_holes_are_drawn_at(tmp_path) -> None:
    out = FP._apply_hole_column(_ir(), image_path=_sheet(tmp_path, 9.0), text=TEXT)
    assert {f["center"][0] for f in out["features"]} == {9.0}
    assert {f["position_source"] for f in out["features"]} == {"read"}
    assert [f["center"][1] for f in out["features"]] == YS, "only x moves"
    rec = out["metadata"]["hole_column_from_ink"]
    assert (rec["from_x"], rec["to_x"], rec["holes"]) == (15.0, 9.0, 4)
    assert abs(rec["measured_x"] - 9.0) < 0.5, "the measurement, not the printed number, is what was recorded"


def test_a_column_already_where_it_is_drawn_stays(tmp_path) -> None:
    ir = _ir()
    assert FP._apply_hole_column(ir, image_path=_sheet(tmp_path, 15.0), text=TEXT) is ir


def test_a_position_the_sheet_read_is_never_moved(tmp_path) -> None:
    ir = _ir(source="read")
    assert FP._apply_hole_column(ir, image_path=_sheet(tmp_path, 9.0), text=TEXT) is ir


def test_a_distance_nobody_printed_is_the_measurement_and_stays_a_layout_guess(tmp_path) -> None:
    out = FP._apply_hole_column(_ir(), image_path=_sheet(tmp_path, 9.0), text="SS2.3t 4-φ7 500 160")
    xs = {f["center"][0] for f in out["features"]}
    assert len(xs) == 1 and abs(next(iter(xs)) - 9.0) <= 0.5
    assert {f["position_source"] for f in out["features"]} == {"pitch_centred"}
    assert out["metadata"]["hole_column_from_ink"]["printed"] is False


def test_the_step_stands_down_when_it_should(tmp_path, monkeypatch) -> None:
    sheet = _sheet(tmp_path, 9.0)
    ir = _ir()
    assert FP._apply_hole_column(ir, image_path=None, text=TEXT) is ir
    two = _ir()
    two["entities"].append({"kind": "rect", "id": "b", "corner": [900, 0], "width": 5.0, "height": 5.0})
    assert FP._apply_hole_column(two, image_path=sheet, text=TEXT) is two
    monkeypatch.setenv("FACTORY_HOLE_COLUMN", "0")
    assert FP._apply_hole_column(ir, image_path=sheet, text=TEXT) is ir


def test_a_distance_only_the_model_read_is_a_candidate_too(tmp_path) -> None:
    sheet = _sheet(tmp_path, 9.0)
    out = FP._apply_hole_column(_ir(), image_path=sheet, text="SS2.3t 500 160", extra_numbers=[9.0, 30.0])
    assert {f["center"][0] for f in out["features"]} == {9.0}
