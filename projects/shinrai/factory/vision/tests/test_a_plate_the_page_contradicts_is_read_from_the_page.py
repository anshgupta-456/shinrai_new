"""A plate and holes the page does not draw are replaced by the ones it does.

Observed: a plate with a few plain and countersunk holes came back as a much wider plate with a column
of holes -- an extent printed nowhere on the sheet. The detector finds no
outline for proportions the page does not contain, so the model's extent is testable, and the
printed numbers are the only candidates.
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
from engineering_parser.stated_holes import extent_supported, repair_extent  # noqa: E402

S = 6.0
W, H = 38.0, 80.0
X0, Y_BOT = 500, 1300
HOLES = [(19.0, 7.5, 6.0), (19.0, 72.5, 6.0), (17.5, 50.0, 5.5), (25.5, 30.0, 5.5)]
TEXT = "A 2-Ø6  38  3  2-M5用皿モミ  12.5  4-R3"


def _px(x, y):
    return int(round(X0 + S * x)), int(round(Y_BOT - S * y))


def _sheet(tmp_path: Path) -> Path:
    page = np.full((1500, 1200), 255, dtype=np.uint8)
    cv2.rectangle(page, _px(0, H), _px(W, 0), 0, 3)
    for x, y, d in HOLES:
        c = _px(x, y)
        cv2.circle(page, c, int(d / 2 * S), 0, 2)
        cv2.line(page, (c[0] - 20, c[1]), (c[0] + 20, c[1]), 0, 1)
        cv2.line(page, (c[0], c[1] - 20), (c[0], c[1] + 20), 0, 1)
    cv2.rectangle(page, (30, 30), (1170, 1470), 0, 2)                  # the sheet's border
    cv2.rectangle(page, (700, 1100), (1150, 1440), 0, 2)               # a title block
    out = tmp_path / "plate.png"
    cv2.imwrite(str(out), page)
    return out


def _ir(w=125.0, h=80.0) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [62.5, 10.0 * (i + 1)], "diameter": 5.0}
                     for i in range(8)],
        "dimensions": [{"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"}],
        "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
    }


def test_the_page_supports_the_drawn_proportions_and_not_the_invented_ones(tmp_path) -> None:
    sheet = _sheet(tmp_path)
    assert extent_supported(sheet, W, H) and not extent_supported(sheet, 125.0, 80.0)


def test_the_extent_is_the_one_printed_number_the_page_agrees_with(tmp_path) -> None:
    assert repair_extent(_sheet(tmp_path), 125.0, 80.0, [38.0, 3.0, 12.5, 5.0]) == (W, 80.0)


def test_no_printed_number_that_fits_changes_nothing(tmp_path) -> None:
    assert repair_extent(_sheet(tmp_path), 125.0, 80.0, [3.0, 12.5, 5.0]) is None
    assert repair_extent(_sheet(tmp_path), W, H, [38.0, 80.0]) is None          # already right


def test_the_plate_and_every_stated_hole_come_from_the_page(tmp_path) -> None:
    out = FP._apply_extent_and_stated_holes(_ir(), image_path=_sheet(tmp_path), text=TEXT)
    rect = out["entities"][0]
    assert (rect["width"], rect["height"]) == (W, 80.0)
    holes = sorted((f["center"][0], f["center"][1], f["diameter"]) for f in out["features"])
    assert len(holes) == 4 and {f["position_source"] for f in out["features"]} == {"ink_measured"}
    for want in HOLES:
        assert any(abs(g[0] - want[0]) <= 0.4 and abs(g[1] - want[1]) <= 0.4 for g in holes), (want, holes)
    assert out["metadata"]["extent_from_ink"] == {"from": [125.0, 80.0], "to": [W, 80.0]}
    assert out["dimensions"] == [], "the model's stray extent dimension is dropped"


def test_a_plate_the_page_supports_is_left_alone(tmp_path) -> None:
    ir = _ir(W, H)
    assert FP._apply_extent_and_stated_holes(ir, image_path=_sheet(tmp_path), text=TEXT) is ir


def test_the_step_stands_down_when_it_should(tmp_path, monkeypatch) -> None:
    sheet = _sheet(tmp_path)
    ir = _ir()
    assert FP._apply_extent_and_stated_holes(ir, image_path=None, text=TEXT) is ir
    monkeypatch.setenv("FACTORY_EXTENT_FROM_INK", "0")
    assert FP._apply_extent_and_stated_holes(ir, image_path=sheet, text=TEXT) is ir


def test_records_about_the_models_own_holes_do_not_outlive_them(tmp_path) -> None:
    ir = _ir()
    ir["metadata"] = {"hole_diameters_copied": {"count": 4, "diameters": [5.0], "ids": ["h1"]}, "keep": 1}
    out = FP._apply_extent_and_stated_holes(ir, image_path=_sheet(tmp_path), text=TEXT)
    assert "hole_diameters_copied" not in out["metadata"] and out["metadata"]["keep"] == 1


def test_an_extent_the_sheet_prints_is_never_replaced_even_if_its_outline_is_not_found(tmp_path) -> None:
    ir = _ir(125.0, 80.0)
    text = TEXT + "  125  80"                                    # the sheet really does print both sides
    assert FP._apply_extent_and_stated_holes(ir, image_path=_sheet(tmp_path), text=text) is ir
