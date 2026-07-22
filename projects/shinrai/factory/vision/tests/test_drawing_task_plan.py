"""Drawing task planner unit tests."""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for p in (KERNEL, VISION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from drawing_task_plan import (  # noqa: E402
    extract_handwriting_annotations,
    merge_annotations_into_ir,
    plan_drawing_tasks,
    should_plan_tasks,
)
from task_reverify import brief_task_reverify  # noqa: E402


def test_should_plan_multi_page():
    assert should_plan_tasks(page_count=3, complexity="simple", ocr_text="plate 100x80")


def test_should_plan_handwriting():
    assert should_plan_tasks(page_count=1, complexity="simple", ocr_text="手書き修正 φ10→φ12")


def test_extract_handwriting_from_markdown():
    md = "> [handwritten note]: change hole to M8\n注意事項: 表面処理なし"
    anns = extract_handwriting_annotations("", doc_markdown=md)
    assert len(anns) >= 2
    assert any("M8" in a.get("text", "") for a in anns)


def test_plan_tasks_geometry_page():
    ocr = "<PAGE>\n見積依頼書\n<PAGE>\n120 80 t=10 6-φ7"
    plan = plan_drawing_tasks(ocr, page_count=2, complexity="complex")
    assert plan.geometry_page == 2
    assert plan.tasks[0].status == "done"
    assert any(t.kind == "extract_geometry" and t.status == "pending" for t in plan.tasks)


def test_task_reverify_brief_mismatch():
    ocr = "120 80 t=10"
    plan = plan_drawing_tasks(ocr, page_count=1, complexity="complex")
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r1", "width": 100, "height": 80}],
        "features": [
            {"kind": "hole", "id": "h1", "diameter": 7, "center": [50, 40]}
        ],
        "ops": [{"kind": "extrude", "profile": "r1", "height": 10}],
        "metadata": {
            "designer_brief": {
                "plate_width_mm": 120,
                "plate_height_mm": 80,
                "thickness_mm": 10,
                "hole_count": 6,
                "hole_diameter_mm": 7,
            }
        },
    }
    items = brief_task_reverify(ir, plan, ocr_text=ocr)
    assert any(c["code"] == "task_brief_width_mismatch" for c in items)


def test_merge_annotations_dedupes():
    ir = {"annotations": [{"kind": "note", "text": "existing"}]}
    out = merge_annotations_into_ir(ir, [{"kind": "note", "text": "existing"}, {"kind": "note", "text": "new"}])
    assert len(out["annotations"]) == 2
