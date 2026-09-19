"""Stage 6 features: ids resolved, coords from evidence, unknown types kept."""
from __future__ import annotations

from drawing_pipeline.ir import call


def _pkg(holes, ocr=(), spatial=()):
    return {
        "pages": (
            {
                "page_id": "page_001",
                "ocr": ocr,
                "holes": holes,
                "page_notes": (),
                "geometry": {},
                "scale": {},
                "spatial": spatial,
                "links": (),
            },
        )
    }


def test_6_unknown_feature_type_survives_as_proposed():
    pkg = _pkg(({"id": "h1", "center_px": (10.0, 20.0)},))
    rows = (
        {
            "feature_type": "weld_stud_boss",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
            "page_id": "page_001",
        },
    )
    features = call("ir.features", pkg, features=rows)
    assert len(features) == 1
    assert features[0]["feature_type"] == "weld_stud_boss"
    assert features[0]["status"] == "proposed"
    assert features[0]["kind"] == "feature"
    assert features[0]["geometry_refs"] == ("h1",)
    assert features[0]["realizable"] is False


def test_structural_outline_survives_as_a_gap_not_a_delete():
    pkg = _pkg(({"id": "outline_1", "bbox": (0.0, 0.0, 80.0, 40.0)},))
    rows = (
        {
            "feature_type": "outline",
            "geometry_refs": ("outline_1",),
            "linked_ocr": (),
            "page_id": "page_001",
        },
    )
    features = call("ir.features", pkg, features=rows)
    assert len(features) == 1
    assert features[0]["feature_type"] == "outline"
    assert features[0]["structural"] is True
    assert features[0]["realizable"] is False
    assert features[0]["status"] == "proposed"


def test_unknown_type_is_not_structural():
    pkg = _pkg(({"id": "h1", "center_px": (10.0, 20.0)},))
    rows = ({"feature_type": "weld_stud_boss", "geometry_refs": ("h1",), "linked_ocr": ()},)
    features = call("ir.features", pkg, features=rows)
    assert features[0]["structural"] is False


def test_7_centre_comes_from_the_evidence_id_not_the_look():
    pkg = _pkg(({"id": "h1", "center_px": (40.0, 60.0)},))
    rows = (
        {
            "feature_type": "hole",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
            "bbox": [0, 0, 1, 1],
            "center": [0, 0],
        },
    )
    features = call("ir.features", pkg, features=rows)
    assert features[0]["center"] == (40.0, 60.0)
    assert features[0].get("bbox") != [0, 0, 1, 1]
    assert "bbox" not in features[0] or features[0]["bbox"] != [0, 0, 1, 1]


def test_7_bbox_comes_from_the_evidence_id_not_the_look():
    pkg = _pkg(({"id": "h1", "center_px": (40.0, 60.0), "bbox": (10.0, 20.0, 30.0, 50.0)},))
    rows = (
        {
            "feature_type": "hole",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
            "bbox": [0, 0, 1, 1],
        },
    )
    features = call("ir.features", pkg, features=rows)
    assert features[0]["bbox"] == (10.0, 20.0, 30.0, 50.0)
    assert features[0]["center"] == (40.0, 60.0)


def test_5_unbound_hole_has_no_fabricated_diameter():
    pkg = _pkg(({"id": "h1", "center_px": (8.0, 9.0)},))
    rows = ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},)
    features = call("ir.features", pkg, features=rows)
    assert features[0]["status"] == "proposed"
    assert "diameter_mm" not in features[0]
    assert "diameter_mm" not in (features[0].get("params") or {})
    assert features[0]["center"] == (8.0, 9.0)


def test_bound_diameter_is_copied_from_the_package():
    pkg = _pkg(({"id": "h1", "center_px": (8.0, 9.0), "diameter_mm": 12.0},))
    rows = ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},)
    features = call("ir.features", pkg, features=rows)
    assert features[0]["params"]["diameter_mm"] == 12.0
    assert "diameter_mm" not in features[0]


def test_near_and_inside_never_become_features():
    """Pairwise spatial junk is why Sketch downloaded a 99 MB job and showed vision-failed."""
    pkg = _pkg(
        tuple({"id": f"h{i}", "center_px": (float(i), 0.0)} for i in range(1, 6)),
        spatial=(
            {"type": "near", "members": ("h1", "h2"), "geometry_refs": ("h1", "h2")},
            {"type": "inside", "members": ("h3", "outline"), "geometry_refs": ("h3", "outline")},
            {"type": "concentric", "members": ("h1", "h2")},
        ),
    )
    rows = (
        {"feature_type": "slot", "geometry_refs": ("h1",), "linked_ocr": ()},
        {"feature_type": "near", "geometry_refs": ("h1", "h2")},
        {"feature_type": "inside", "geometry_refs": ("h3", "outline")},
    )
    ir = call("ir.represent", pkg, features=rows)
    types = tuple(item["feature_type"] for item in ir["features"])
    assert types == ("slot",)
    rel_types = tuple(item["type"] for item in ir["relationships"])
    assert "near" not in rel_types
    assert "inside" not in rel_types
    assert "concentric" in rel_types


def test_represent_joins_features_dimensions_and_relationships():
    pkg = _pkg(
        ({"id": "h1", "center_px": (10.0, 20.0)}, {"id": "h2", "center_px": (30.0, 40.0)}),
        ocr=({"id": "ocr_1", "text": "143", "original_text": "143", "bbox": (1.0, 2.0, 3.0, 4.0)},),
        spatial=({"type": "concentric", "members": ("h1", "h2")},),
    )
    rows = (
        {"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1",)},
        {"feature_type": "concentric", "geometry_refs": ("h1", "h2")},
    )
    ir = call("ir.represent", pkg, features=rows)
    assert tuple(item["feature_type"] for item in ir["features"]) == ("hole",)
    assert ir["features"][0]["kind"] == "feature"
    assert ir["features"][0]["center"] == (10.0, 20.0)
    assert ir["dimensions"][0]["kind"] == "dimension"
    assert ir["dimensions"][0]["bbox"] == (1.0, 2.0, 3.0, 4.0)
    types = tuple(item["type"] for item in ir["relationships"])
    assert "concentric" in types
    assert all(item["kind"] == "relationship" for item in ir["relationships"])
    assert ir["features"][0]["linked_dimensions"] == (ir["dimensions"][0]["id"],)
    assert "constraints" in ir
    assert any(item["type"] == "concentric" and item["kind"] == "constraint" for item in ir["constraints"])
    assert any(item.get("type") == "dimension" for item in ir["constraints"])


def test_sku_selected_dimension_roles_size_the_measured_outline():
    outline = {"id": "outline_1", "bbox": (20.0, 40.0, 700.0, 150.0)}
    ocr = (
        {"id": "ocr_w", "text": "306", "original_text": "306", "bbox": (300, 160, 350, 180)},
        {"id": "ocr_h", "text": "50", "original_text": "50", "bbox": (5, 80, 35, 120)},
        {"id": "ocr_t", "text": "SS16t", "original_text": "SS16t", "bbox": (40, 10, 100, 30)},
        {"id": "ocr_noise", "text": "2026", "original_text": "2026", "bbox": (1, 1, 20, 10)},
    )
    pkg = {
        "pages": (
            {
                "page_id": "page_001",
                "ocr": ocr,
                "holes": (),
                "page_notes": (),
                "geometry": {"outline": outline, "outlines": (outline,)},
                "scale": {},
                "spatial": (),
                "links": (),
            },
        )
    }
    rows = (
        {"feature_type": "outline", "geometry_refs": ("outline_1",), "linked_ocr": ()},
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
            "linked_ocr": ("ocr_h",),
        },
        {
            "feature_type": "dimension",
            "role": "thickness",
            "geometry_refs": ("outline_1",),
            "linked_ocr": ("ocr_t",),
        },
    )
    ir = call("ir.represent", pkg, features=rows)
    feature = ir["features"][0]
    assert feature["params"]["width_mm"] == 306.0
    assert feature["params"]["height_mm"] == 50.0
    assert feature["params"]["thickness_mm"] == 16.0
    assert 2026.0 not in feature["params"].values()


def test_operator_assignment_stamps_source_and_keeps_said_status():
    pkg = _pkg(({"id": "h1", "center_px": (1.0, 2.0)},))
    rows = (
        {
            "id": "feature_001",
            "feature_type": "hole",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
        },
    )
    ir = call(
        "ir.represent",
        pkg,
        features=rows,
        assignment={"feature_001": {"status": "modified"}},
    )
    assert ir["features"][0]["status"] == "modified"
    assert ir["features"][0]["source"] == "operator"
    assert ir["features"][0]["center"] == (1.0, 2.0)


def test_operator_feature_rows_in_assignment_rebuild_the_ir():
    pkg = _pkg(({"id": "h1", "center_px": (8.0, 9.0)},))
    ir = call(
        "ir.represent",
        pkg,
        features=(),
        assignment=({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},),
    )
    assert ir["features"][0]["feature_type"] == "hole"
    assert ir["features"][0]["center"] == (8.0, 9.0)


def test_confidence_copied_from_the_evidence_id():
    pkg = _pkg(({"id": "h1", "center_px": (8.0, 9.0), "confidence": 0.88},))
    rows = ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},)
    features = call("ir.features", pkg, features=rows)
    assert features[0]["confidence"] == 0.88


def test_6_filtering_realized_types_is_a_mutant():
    from drawing_pipeline.ir.features import REALIZED_FEATURE_TYPES

    pkg = _pkg(({"id": "h1", "center_px": (10.0, 20.0)},))
    rows = (
        {
            "feature_type": "weld_stud_boss",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
        },
    )
    features = call("ir.features", pkg, features=rows)
    mutant = tuple(item for item in features if item["feature_type"] in REALIZED_FEATURE_TYPES)
    assert features[0]["feature_type"] == "weld_stud_boss"
    assert mutant == ()


def test_5_fabricating_diameter_from_pixels_is_a_mutant():
    pkg = _pkg(({"id": "h1", "center_px": (8.0, 9.0), "radius_px": 10.0},))
    rows = ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},)
    features = call("ir.features", pkg, features=rows)
    mutant = 2.0 * 10.0
    assert "diameter_mm" not in (features[0].get("params") or {})
    assert features[0].get("params", {}).get("diameter_mm") != mutant


def test_7_copying_a_look_bbox_is_a_mutant():
    look = [0, 0, 1, 1]
    pkg = _pkg(({"id": "h1", "center_px": (40.0, 60.0)},))
    rows = (
        {
            "feature_type": "hole",
            "geometry_refs": ("h1",),
            "linked_ocr": (),
            "bbox": look,
        },
    )
    features = call("ir.features", pkg, features=rows)
    assert features[0].get("bbox") != look
    assert features[0]["center"] == (40.0, 60.0)


def test_linked_ocr_keeps_the_consensus_reading_ids():
    pkg = _pkg(
        ({"id": "h1", "center_px": (8.0, 9.0)},),
        ocr=({"id": "ocr_1", "text": "φ12", "original_text": "φ12", "bbox": (1.0, 2.0, 3.0, 4.0)},),
    )
    rows = ({"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ("ocr_1", "ghost")},)
    features = call("ir.features", pkg, features=rows)
    assert features[0]["linked_ocr"] == ("ocr_1",)


def test_15_reference_is_not_a_driving_constraint():
    pkg = _pkg(
        ({"id": "h1", "center_px": (10.0, 20.0)},),
        ocr=(
            {"id": "ocr_ref", "text": "(46)", "original_text": "(46)", "bbox": (10.0, 11.0, 12.0, 13.0)},
            {"id": "ocr_drv", "text": "143", "original_text": "143", "bbox": (20.0, 21.0, 22.0, 23.0)},
        ),
    )
    rows = (
        {"feature_type": "hole", "geometry_refs": ("h1",), "linked_ocr": ()},
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_ref",), "role": "reference", "driving": False},
        {"feature_type": "dimension", "geometry_refs": ("h1",), "linked_ocr": ("ocr_drv",), "driving": True},
    )
    ir = call("ir.represent", pkg, features=rows)
    ref_ids = frozenset(item["id"] for item in ir["dimensions"] if item.get("driving") is False)
    drv_ids = frozenset(item["id"] for item in ir["dimensions"] if item.get("driving") is not False)
    cst_dims = frozenset(item.get("dimension_id") for item in ir["constraints"] if item.get("type") == "dimension")
    assert ref_ids.isdisjoint(cst_dims)
    assert drv_ids <= cst_dims
