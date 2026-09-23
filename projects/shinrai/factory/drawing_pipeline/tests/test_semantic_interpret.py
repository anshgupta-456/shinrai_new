"""Stage 5 interpret: ids only. Ghost refs drop. A plugin row is the look."""
from __future__ import annotations

import pytest

from drawing_pipeline.semantic import PLUGINS, call


def _pkg(holes, ocr, page_id="page_001"):
    return {
        "pages": (
            {
                "page_id": page_id,
                "ocr": ocr,
                "holes": holes,
                "page_notes": (),
                "geometry": {},
                "scale": {},
                "spatial": (),
                "links": (),
            },
        )
    }


def _four_holes():
    return tuple({"id": f"h{i}"} for i in range(1, 5))


def _phi_ocr():
    return ({"id": "ocr_001", "text": "4-φ12", "original_text": "4-φ12"},)


def test_injected_ask_keeps_a_linked_pattern():
    holes = _four_holes()
    pkg = _pkg(holes, _phi_ocr())

    def ask(**_k):
        return (
            {
                "feature_type": "hole_pattern",
                "count": 4,
                "geometry_refs": ("h1", "h2", "h3", "h4"),
                "linked_ocr": ("ocr_001",),
                "confidence": 0.9,
            },
        )

    features = call("semantic.interpret", pkg, ask=ask)
    assert len(features) == 1
    assert features[0]["feature_type"] == "hole_pattern"
    assert features[0]["count"] == 4
    assert features[0]["geometry_refs"] == ("h1", "h2", "h3", "h4")
    assert features[0]["linked_ocr"] == ("ocr_001",)
    assert features[0]["page_id"] == "page_001"


def test_a_ghost_geometry_ref_is_marked_not_deleted():
    """P5 ④ — this test pinned the OLD contract and the contract changed.

    MEASURED: 29 of 40 stored extractions cite an id they never declared,
    so deleting them is the common path and not the rare one. A reading
    that got its citation wrong and a reading that was never made are
    different defects; `drop_unresolvable` made them look identical.
    Stage 7 still refuses to extrude a `resolved: False` row — the record
    widened, the solid did not."""
    pkg = _pkg(_four_holes(), _phi_ocr())

    def ask(**_k):
        return (
            {"feature_type": "hole_pattern", "geometry_refs": ("ghost_id",), "linked_ocr": ()},
            {"feature_type": "invented", "geometry_refs": (), "linked_ocr": ()},
            {"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},
        )

    features = call("semantic.interpret", pkg, ask=ask)
    by_type = {item["feature_type"]: item for item in features}
    assert set(by_type) == {"hole_pattern", "invented", "hole"}
    assert by_type["hole_pattern"]["resolved"] is False
    assert by_type["hole_pattern"]["unresolved_refs"] == ("ghost_id",)
    assert by_type["invented"]["resolved"] is False
    assert by_type["hole"]["geometry_refs"] == ("h1",)
    assert "resolved" not in by_type["hole"]


def test_missing_ask_uses_cpu_when_the_gpu_url_is_empty():
    pkg = _pkg(_four_holes(), _phi_ocr())
    features = call("semantic.interpret", pkg)
    assert features
    assert features[0]["feature_type"] == "hole_pattern"
    assert "bbox" not in features[0]


def test_interpret_passes_skill_markdown_and_the_page_image(tmp_path):
    seen = {}
    png = tmp_path / "page.png"
    png.write_bytes(b"\x89PNG\r\n")

    def ask(**kwargs):
        seen["skills"] = kwargs.get("skills")
        seen["image"] = kwargs.get("image")
        seen["package"] = kwargs.get("package")
        return ()

    pkg = _pkg(_four_holes(), _phi_ocr())
    call("semantic.interpret", pkg, images=(("page_001", str(png)),), ask=ask)
    assert set(seen["skills"]) == set(call("skills.bundle"))
    assert "Never invent geometry" in seen["skills"]["hole_patterns"]
    assert seen["image"] == str(png)
    assert seen["package"] is pkg


def test_register_swaps_the_plugin_without_editing_interpret():
    seen = {"n": 0}

    def other_ask(**_k):
        seen["n"] += 1
        return ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},)

    call("plugins.register", "other", {"ask": other_ask, "model": "other-weights"})
    pkg = _pkg(_four_holes(), _phi_ocr())
    features = call("semantic.interpret", pkg, plugin="other")
    assert seen["n"] == 1
    assert features[0]["feature_type"] == "hole"
    assert "other" in call("semantic.plugins")
    del PLUGINS["other"]


def test_coordinate_keys_are_stripped_but_a_read_value_is_not():
    """P4 — `diameter_mm` used to be stripped here beside `bbox`.

    A READ VALUE AND A COORDINATE ARE NOT THE SAME RISK. The model's own
    boxes scored IoU≈0 on this stack, so positions stay refused; a
    magnitude printed on the sheet is the one thing this lane reads better
    than the ink lane measures it, and it now survives to be RANKED
    against the ink in S5 rather than deleted before anyone can."""
    pkg = _pkg(_four_holes(), _phi_ocr())

    def ask(**_k):
        return (
            {
                "feature_type": "hole",
                "geometry_refs": ("h1",),
                "linked_ocr": (),
                "bbox": [1, 2, 3, 4],
                "center": [10, 10],
                "diameter_mm": 12,
            },
        )

    features = call("semantic.interpret", pkg, ask=ask)
    assert "bbox" not in features[0]
    assert "center" not in features[0]
    assert features[0]["diameter_mm"] == 12
    assert features[0]["geometry_refs"] == ("h1",)


def test_model_dimension_role_survives_unless_evidence_marks_reference():
    ocr = (
        {"id": "ocr_w", "text": "306", "original_text": "306"},
        {"id": "ocr_ref", "text": "(50)", "original_text": "(50)"},
    )
    pkg = _pkg(({"id": "outline_1"},), ocr)

    def ask(**_k):
        return (
            {
                "feature_type": "dimension",
                "role": "width",
                "geometry_refs": ("outline_1",),
                "linked_ocr": ("ocr_w",),
            },
            {
                "feature_type": "dimension",
                "role": "height",
                "geometry_refs": ("outline_1",),
                "linked_ocr": ("ocr_ref",),
            },
        )

    features = call("semantic.interpret", pkg, ask=ask)
    assert features[0]["role"] == "width"
    assert features[0]["driving"] is True
    assert features[1]["role"] == "reference"
    assert features[1]["driving"] is False


def test_cam_screenshot_completes_vision_interpretation():
    page = {
        "page_id": "page_002",
        "page_role": "cam_screenshot",
        "ocr": ({"id": "ocr_dlg", "text": "パターン作図"},),
        "holes": (),
        "page_notes": (),
        "geometry": {},
        "scale": {},
        "spatial": (),
        "links": (),
    }

    seen = {"calls": 0}

    def ask(**_k):
        seen["calls"] += 1
        return (
            {
                "feature_type": "title_block",
                "role": "feature",
                "geometry_refs": (),
                "linked_ocr": ("ocr_dlg",),
            },
        )

    features = call("semantic.interpret", {"pages": (page,)}, ask=ask)
    assert seen["calls"] == 1
    assert features[0]["linked_ocr"] == ("ocr_dlg",)
