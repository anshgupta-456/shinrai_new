"""A plate corner takes the radius its drawn outline shows, from the radii the sheet states.

MEASURED 2026-10-21 on a three-part sheet whose strips drew R5 / R10 / R20 corners: every one came
out square-cornered. The step chooses among stated radii only, and a corner the ink does not
settle stays square.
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

S = 2.5
W, H = 120.0, 60.0
X0, Y_BOT = 200, 600


def _px(x, y):
    return int(round(X0 + S * x)), int(round(Y_BOT - S * y))


def _sheet(tmp_path, radii: dict[str, float]) -> Path:
    page = np.full((800, 800), 255, dtype=np.uint8)
    r = {k: radii.get(k, 0.0) for k in ("bottom_left", "bottom_right", "top_right", "top_left")}
    pts = []
    for name, (cx, cy, a0) in {
        "bottom_left": (0, 0, 180), "bottom_right": (W, 0, 270), "top_right": (W, H, 0), "top_left": (0, H, 90),
    }.items():
        rr = r[name]
        sx = 1 if cx == 0 else -1
        sy = 1 if cy == 0 else -1
        ccx, ccy = cx + sx * rr, cy + sy * rr
        for a in np.linspace(a0, a0 + 90, 20):
            pts.append((ccx + rr * np.cos(np.radians(a)), ccy + rr * np.sin(np.radians(a))))
    # order the vertices counter-clockwise starting at bottom-left's arc
    pts = np.array([[*_px(x, y)] for x, y in pts], dtype=np.int32)
    cv2.polylines(page, [pts], True, 0, 2)
    for x, y in ((10, 30), (110, 30), (60, 10), (60, 50)):
        cv2.circle(page, _px(x, y), int(2.5 * S * 2), 0, 2)
    out = tmp_path / "plate.png"
    cv2.imwrite(str(out), page)
    return out


def _ir():
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": W, "height": H}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": 10.0}
                     for i, (x, y) in enumerate(((10, 30), (110, 30), (60, 10), (60, 50)))],
        "dimensions": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
    }


def test_a_rounded_corner_takes_the_stated_radius_and_square_ones_stay_square(tmp_path) -> None:
    sheet = _sheet(tmp_path, {"top_left": 10.0, "top_right": 10.0})
    out = FP._apply_corner_radii(_ir(), image_path=sheet, text="R10 R5 R20")
    got = out["metadata"].get("corner_radii_from_ink", {}).get("corners")
    assert got == {"top_right": 10.0, "top_left": 10.0}, got
    assert out["entities"][0]["kind"] == "path"


def test_a_plate_drawn_square_is_left_a_rectangle(tmp_path) -> None:
    ir = _ir()
    out = FP._apply_corner_radii(ir, image_path=_sheet(tmp_path, {}), text="R10 R5")
    assert out is ir


def test_no_stated_radius_means_nothing_to_choose_from(tmp_path) -> None:
    ir = _ir()
    assert FP._apply_corner_radii(ir, image_path=_sheet(tmp_path, {"top_left": 10.0}), text="") is ir


def test_the_step_stands_down_when_it_should(tmp_path, monkeypatch) -> None:
    sheet = _sheet(tmp_path, {"top_left": 10.0})
    ir = _ir()
    assert FP._apply_corner_radii(ir, image_path=None, text="R10") is ir
    monkeypatch.setenv("FACTORY_CORNER_RADII", "0")
    assert FP._apply_corner_radii(ir, image_path=sheet, text="R10") is ir


def test_the_radii_the_model_read_are_used_when_the_ocr_has_none_and_the_ink_agrees(tmp_path, monkeypatch) -> None:
    import asyncio

    import bend_look

    sheet = _sheet(tmp_path, {"top_left": 10.0, "top_right": 10.0})

    async def read(_png):
        return {"radii": [10.0], "diameters": [], "numbers": []}

    monkeypatch.setattr(bend_look, "ask_callouts", read)
    out = asyncio.run(FP._read_plate_from_page(_ir(), page=sheet, text=""))
    assert out["metadata"]["corner_radii_from_ink"]["corners"] == {"top_right": 10.0, "top_left": 10.0}
    assert out["entities"][0]["kind"] == "path"

    async def misread(_png):
        return {"radii": [40.0], "diameters": [], "numbers": []}

    monkeypatch.setattr(bend_look, "ask_callouts", misread)
    ir = _ir()
    assert asyncio.run(FP._read_plate_from_page(ir, page=sheet, text="")) is ir     # no arc of that size is drawn


def test_a_model_that_is_down_leaves_the_plate_as_it_was(tmp_path, monkeypatch) -> None:
    import asyncio

    import bend_look

    async def down(_png):
        return None

    monkeypatch.setattr(bend_look, "ask_callouts", down)
    ir = _ir()
    assert asyncio.run(FP._read_plate_from_page(ir, page=_sheet(tmp_path, {"top_left": 10.0}), text="")) is ir


def test_stray_extent_dimensions_do_not_follow_a_plate_into_its_rounded_path(tmp_path) -> None:
    sheet = _sheet(tmp_path, {"top_left": 10.0, "top_right": 10.0})
    ir = _ir()
    ir["dimensions"] = [
        {"type": "linear", "id": "w", "value": 120.0, "target": "plate.w", "source": "ocr_callout"},
        {"type": "linear", "id": "w2", "value": 8.0, "target": "plate.w", "source": "vlm"},
        {"type": "linear", "id": "t", "value": 3.0, "target": "plate.t", "source": "ocr_callout"},
    ]
    out = FP._apply_corner_radii(ir, image_path=sheet, text="R10")
    assert [d["id"] for d in out["dimensions"]] == ["w", "t"]
