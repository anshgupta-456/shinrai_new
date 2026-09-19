"""Skill bundle and spec Tests 2, 4, 6, 7, 14, 15 — injected looks, no :8009."""
from __future__ import annotations

from pathlib import Path

import pytest

from drawing_pipeline.semantic import call


def test_bundle_is_the_named_table():
    names = call("skills.bundle")
    assert "sku_cad_extraction" in names
    assert "hole_patterns" in names
    assert "japanese_engineering" in names
    assert "reference_dimensions" in names
    assert "handwriting" in names
    assert "gd_t" not in names
    assert "surface_finish" not in names


def test_sku_skill_restores_the_old_reading_checklist_without_coordinates():
    text = call("skills.load", "sku_cad_extraction")
    assert "overall width" in text.lower()
    assert "overall height" in text.lower()
    assert "thickness" in text.lower()
    assert "title block" in text.lower()
    assert "flat_plate" in text
    assert "geometry_refs" in text
    assert "linked_ocr" in text
    assert "do not write coordinates" in text.lower()


def test_unknown_skill_is_keyerror():
    with pytest.raises(KeyError):
        call("skills.load", "gd_t")


def test_every_bundled_skill_loads_and_forbids_inventing_geometry():
    for name in call("skills.bundle"):
        text = call("skills.load", name)
        assert "4-φ12" in text
        assert "Never invent geometry" in text
        from drawing_pipeline.semantic.skills import JOBS

        assert JOBS[name] in text
        assert "## When" in text
        assert "## Cite" in text
        assert "## Never" in text


def _pkg(ocr, holes, extra=None):
    page = {
        "page_id": "page_001",
        "ocr": ocr,
        "holes": holes,
        "page_notes": (),
        "geometry": {},
        "scale": {},
        "spatial": (),
        "links": (),
        **(extra or {}),
    }
    return {"pages": (page,)}


def test_2_four_circles_and_callout_are_one_pattern():
    holes = tuple({"id": f"h{i}"} for i in range(1, 5))
    ocr = ({"id": "ocr_001", "text": "4-φ12", "original_text": "4-φ12"},)
    pkg = _pkg(ocr, holes)

    def ask(**_k):
        return (
            {
                "feature_type": "hole_pattern",
                "count": 4,
                "geometry_refs": ("h1", "h2", "h3", "h4"),
                "linked_ocr": ("ocr_001",),
            },
        )

    features = call("semantic.interpret", pkg, ask=ask)
    assert len(features) == 1
    assert features[0]["feature_type"] == "hole_pattern"
    assert features[0]["count"] == 4
    assert features[0]["geometry_refs"] == ("h1", "h2", "h3", "h4")


def test_4_chamfer_keeps_japanese_verbatim():
    ocr = ({"id": "ocr_m", "text": "面取り", "original_text": "面取り", "language": "ja"},)
    pkg = _pkg(ocr, ({"id": "edge_1"},))

    def ask(**_k):
        return ({"feature_type": "chamfer", "geometry_refs": ("edge_1",), "linked_ocr": ("ocr_m",)},)

    features = call("semantic.interpret", pkg, ask=ask)
    assert features[0]["feature_type"] == "chamfer"
    assert pkg["pages"][0]["ocr"][0]["original_text"] == "面取り"


def test_6_unknown_feature_type_is_kept():
    pkg = _pkg(({"id": "ocr_001", "text": "foo"},), ({"id": "h1"},))

    def ask(**_k):
        return ({"feature_type": "weld_stud_boss", "geometry_refs": ("h1",), "linked_ocr": ("ocr_001",)},)

    features = call("semantic.interpret", pkg, ask=ask)
    assert features[0]["feature_type"] == "weld_stud_boss"


def test_7_positions_are_not_on_the_feature():
    pkg = _pkg(({"id": "ocr_001", "text": "φ12"},), ({"id": "h1", "center": (100, 100)},))

    def ask(**_k):
        return ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ("ocr_001",), "bbox": [0, 0, 1, 1]},)

    features = call("semantic.interpret", pkg, ask=ask)
    assert "bbox" not in features[0]
    assert "center" not in features[0]


def test_14_struck_text_is_not_driving():
    ocr = (
        {"id": "ocr_old", "text": "70", "original_text": "70", "struck": True},
        {"id": "ocr_new", "text": "51", "original_text": "51"},
    )
    pkg = _pkg(ocr, ({"id": "h1"},))

    def ask(**_k):
        return (
            {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_old",)},
            {"feature_type": "correction", "geometry_refs": ("h1",), "linked_ocr": ("ocr_new",)},
        )

    features = call("semantic.interpret", pkg, ask=ask)
    by_type = {item["feature_type"]: item for item in features}
    assert by_type["dimension"]["driving"] is False
    assert by_type["correction"]["driving"] is not False


def test_15_parenthesised_value_is_reference():
    ocr = (
        {"id": "ocr_ref", "text": "(46)", "original_text": "(46)"},
        {"id": "ocr_drv", "text": "143", "original_text": "143"},
    )
    pkg = _pkg(ocr, ({"id": "h1"},))

    def ask(**_k):
        return (
            {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_ref",)},
            {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_drv",)},
        )

    features = call("semantic.interpret", pkg, ask=ask)
    roles = {item["linked_ocr"]: item for item in features}
    assert roles[("ocr_ref",)]["driving"] is False
    assert roles[("ocr_ref",)]["role"] == "reference"
    assert roles[("ocr_drv",)]["driving"] is not False
