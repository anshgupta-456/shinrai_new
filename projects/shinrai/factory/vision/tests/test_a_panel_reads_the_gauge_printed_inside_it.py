"""Each panel of a ruled sheet takes the gauge printed INSIDE it, not the sheet's first.

MEASURED 2026-10-21 on a customer sheet: three parts, each titled with its own gauge
(`SS4.5t`, `SS2.3t`, `SS2.3t bend`). The strip titled 4.5 came back 9 mm -- the model's guess --
because its crop was re-read on its own and the title came back as `5ら45`, while the whole-page
read had it right. The page's OCR regions carry positions, so a panel's own text is the regions
inside it. Handing every panel the whole sheet's notes would give all of them the FIRST gauge.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
from factory_kernel.merge import apply_printed_gauge, harvest_sheet_thickness  # noqa: E402

W, H = 3000, 2000


@pytest.fixture()
def page(tmp_path):
    out = tmp_path / "page.png"
    cv2.imwrite(str(out), np.full((H, W), 255, dtype=np.uint8))
    return out


def _region(text: str, x0: int, x1: int) -> dict:
    return {"text": text, "bbox": [float(x0), 100.0, float(x1), 160.0], "page": 1}


def _payload() -> dict:
    return {"regions": [
        _region("SS4,5セレーザー＝4枚", 100, 700),            # panel 1
        _region("SS2.3tレーザー＝4枚", 1100, 1700),           # panel 2
        _region("SS1.6t曲げ＝2枚", 2100, 2800),               # panel 3
        _region("500", 300, 360),                               # a dimension
    ]}


def _made(x0: int, x1: int, tmp: Path):
    return (tmp / "crop.png", (x0, 0), (x1 - x0, H))


def test_a_panel_gets_only_the_regions_inside_it(page) -> None:
    t1 = FP._text_inside_crop(_payload(), _made(0, 1000, page.parent), 1, page)
    t2 = FP._text_inside_crop(_payload(), _made(1000, 2000, page.parent), 1, page)
    assert "4,5" in t1 and "2.3" not in t1 and "1.6" not in t1
    assert "2.3" in t2 and "4,5" not in t2


def test_each_panel_harvests_its_own_gauge(page) -> None:
    gauges = [
        harvest_sheet_thickness(FP._text_inside_crop(_payload(), _made(a, b, page.parent), 1, page))
        for a, b in ((0, 1000), (1000, 2000), (2000, 3000))
    ]
    assert gauges == [4.5, 2.3, 1.6]


def test_a_panel_with_no_text_of_its_own_keeps_what_it_had(page) -> None:
    assert FP._text_inside_crop({"regions": []}, _made(0, 1000, page.parent), 1, page) == ""
    assert FP._text_inside_crop({}, _made(0, 1000, page.parent), 1, page) == ""
    assert FP._text_inside_crop(_payload(), None, 1, page) == ""


def test_the_gauge_is_applied_to_the_panels_own_part() -> None:
    ir = {
        "entities": [{"kind": "rect", "id": "p1_plate", "corner": [0, 0], "width": 18.0, "height": 500.0}],
        "dimensions": [{"type": "linear", "id": "p1_t", "value": 9.0, "target": "p1_plate.t", "source": "vlm"}],
        "ops": [{"kind": "extrude", "profile": "p1_plate", "height": 9.0, "op": "add"}],
    }
    out = apply_printed_gauge(ir, 4.5)
    assert out["ops"][0]["height"] == 4.5
    assert out["dimensions"][0]["value"] == 4.5
