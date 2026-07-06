"""Designer agent fusion tests (offline heuristic path)."""
import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[2] / "vision"
if str(VISION) not in sys.path:
    sys.path.insert(0, str(VISION))

from factory_kernel.hole_normalize import hole_inside_plate

from factory_designer import _heuristic_brief, apply_designer_fusion, build_page_catalog


def test_page_catalog_scores_drawing_over_form():
    form = "部品見積依頼 株式会社テスト TEL FAX 見積書"
    drawing = "図番 尺度 φ7 125mm 40mm t=3 6-φ7 穴"
    ocr = f"{form}\n<PAGE>\n{drawing}"
    cat = build_page_catalog(ocr, 2)
    assert cat[0].page == 2
    assert cat[0].score > cat[1].score


def test_heuristic_brief_picks_hole_count():
    ocr = "板厚 t=3\n<PAGE>\n125mm 40mm 6-φ7 図番 TEST-001"
    brief = _heuristic_brief(ocr, 2, source_name="test.pdf")
    assert brief.hole_count == 6
    assert brief.thickness_mm == 3.0


def test_apply_designer_fusion_normalizes_holes():
    brief = _heuristic_brief(
        "125 40 t=3 6-φ7",
        1,
    )
    brief.hole_count = 6
    brief.hole_diameter_mm = 7.0
    brief.plate_width_mm = 125.0
    brief.plate_height_mm = 40.0
    brief.thickness_mm = 3.0
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125, "height": 40}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [10.0, 200.0], "diameter": 7.0}
            for i in range(1, 7)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }
    out = apply_designer_fusion(ir, brief)
    rect = out["entities"][0]
    for h in out["features"]:
        assert h["kind"] == "hole"
        assert hole_inside_plate(h, rect)
