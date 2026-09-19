"""§4.4 / #6 — one document-level package. Nothing is cropped. Test 1 and Test 5."""
from __future__ import annotations

import ast
import inspect

from drawing_pipeline.evidence import builder, call


DOCUMENT_KEYS = (
    "document_id",
    "pages",
    "parts",
    "bundle_segments",
    "missing_sheets",
    "segment_evidence",
    "cross_document_refs",
    "over_split",
    "under_merge",
    "handwritten_regions",
    "struck_through_values",
    "annotation_colour_px",
    "customer_emphasis_count",
    "boxed_quantities",
)
PAGE_KEYS = (
    "page_id",
    "page_notes",
    "ocr",
    "geometry",
    "holes",
    "scale",
    "spatial",
    "links",
    "annotations",
    "page_role",
    "sheet_style",
)


def test_empty_document_always_has_the_keys():
    out = call("evidence.empty_document")
    assert tuple(out) == DOCUMENT_KEYS
    assert out["pages"] == ()
    assert out["parts"] == ()


def test_empty_page_uses_empty_collections_never_a_special_case():
    page = call("evidence.empty_page")
    assert tuple(page) == PAGE_KEYS
    assert page["holes"] == ()
    assert page["ocr"] == ()
    assert page["page_notes"] == ()
    assert page["spatial"] == ()
    assert page["links"] == ()
    assert page["page_role"] == "unknown"


def test_assemble_one_block_per_page_and_mints_missing_ids():
    out = call(
        "evidence.assemble",
        document_id="job_1",
        pages=(
            {
                "ocr": ({"text": "φ12", "bbox": (1, 1, 8, 8)},),
                "geometry": {
                    "holes": ({"center": (50.0, 80.0), "radius_px": 10.0},),
                    "links": (),
                    "scale": {"px_per_mm": None, "source": None},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    assert out["document_id"] == "job_1"
    assert len(out["pages"]) == 1
    page = out["pages"][0]
    assert tuple(page) == PAGE_KEYS
    assert page["page_id"] == "page_001"
    assert page["ocr"][0]["id"].startswith("ocr_")
    assert page["holes"][0]["id"].startswith("ink_hole_")
    assert "diameter_mm" not in page["holes"][0]


def test_standing_note_is_sheet_scoped_not_part_cropped():
    out = call(
        "evidence.assemble",
        document_id="ks452",
        pages=(
            {
                "ocr": (
                    {"id": "ocr_002", "text": "穴は13φ", "bbox": (10, 10, 80, 24)},
                    {"id": "ocr_001", "text": "4-φ12", "bbox": (40, 40, 90, 55)},
                ),
                "geometry": {"holes": (), "links": (), "scale": {}, "spatial": (), "outline": None},
            },
        ),
    )
    notes = out["pages"][0]["page_notes"]
    assert len(notes) == 1
    assert notes[0]["id"] == "ocr_002"
    assert notes[0]["scope"] == "sheet"
    assert notes[0]["text"] == "穴は13φ"


def test_phi12_linked_to_a_circle_becomes_diameter_12():
    """Test 1 — the Stage 4 bind. Stage 3 never wrote 12 from the token."""
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    ocr = {"id": "ocr_001", "text": "φ12", "normalized_text": "φ12", "bbox": (40, 8, 72, 26)}
    link = {
        "type": "annotates",
        "ocr_ref": "ocr_001",
        "geometry_refs": ("ink_hole_001",),
        "via": "leader_line",
    }
    out = call(
        "evidence.assemble",
        document_id="t1",
        pages=(
            {
                "ocr": (ocr,),
                "geometry": {
                    "holes": (hole,),
                    "links": {"leader_line": (link,), "dimension_span": (), "proximity": ()},
                    "scale": {"px_per_mm": None, "source": None},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    bound = out["pages"][0]["holes"][0]
    assert bound["diameter_mm"] == 12.0
    assert bound["center_px"] == (50.0, 80.0)
    assert out["pages"][0]["ocr"][0]["original_text"] == "φ12"


def test_visible_circle_without_a_readable_dimension_stays_proposed():
    """Test 5 — pixel geometry kept, no fabricated millimetres."""
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    out = call(
        "evidence.assemble",
        document_id="t5",
        pages=(
            {
                "ocr": ({"id": "ocr_garbled", "text": "ł3.2", "bbox": (1, 1, 8, 8)},),
                "geometry": {
                    "holes": (hole,),
                    "links": (),
                    "scale": {"px_per_mm": None, "source": None},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    kept = out["pages"][0]["holes"][0]
    assert "diameter_mm" not in kept
    assert kept["center_px"] == (50.0, 80.0)
    assert kept.get("status", "proposed") == "proposed"


def test_nearby_phi_without_a_link_does_not_become_the_diameter():
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 28.0}
    out = call(
        "evidence.assemble",
        document_id="nolink",
        pages=(
            {
                "ocr": ({"id": "ocr_001", "text": "φ12", "bbox": (200, 200, 240, 220)},),
                "geometry": {
                    "holes": (hole,),
                    "links": (),
                    "scale": {"px_per_mm": 4.0, "source": "printed_scale"},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    kept = out["pages"][0]["holes"][0]
    assert kept.get("diameter_mm") != 12.0
    assert "diameter_mm" not in kept or kept["diameter_mm"] == 2.0 * 28.0 / 4.0


def test_struck_callout_is_not_a_driving_dimension():
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    ocr = {"id": "ocr_001", "text": "φ12", "bbox": (40, 8, 72, 26), "struck": True}
    link = {
        "type": "annotates",
        "ocr_ref": "ocr_001",
        "geometry_refs": ("ink_hole_001",),
        "via": "leader_line",
    }
    out = call(
        "evidence.assemble",
        document_id="t14",
        pages=(
            {
                "ocr": (ocr,),
                "geometry": {
                    "holes": (hole,),
                    "links": (link,),
                    "scale": {},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    assert "diameter_mm" not in out["pages"][0]["holes"][0]


def test_builder_has_no_crop_path():
    tree = ast.parse(inspect.getsource(builder))
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    assert "crop" not in names


def test_page_role_is_classified_from_the_sheet_text():
    order = call(
        "evidence.assemble",
        document_id="role",
        pages=({"ocr": ({"id": "ocr_1", "text": "注文書", "bbox": (10, 10, 80, 24)},), "geometry": {"holes": (), "links": (), "scale": {}, "spatial": ()}},),
    )
    drawing = call(
        "evidence.assemble",
        document_id="role",
        pages=({"ocr": ({"id": "ocr_1", "text": "φ12", "bbox": (10, 10, 40, 24)},), "geometry": {"holes": (), "links": (), "scale": {}, "spatial": ()}},),
    )
    template = call(
        "evidence.assemble",
        document_id="role",
        pages=({"ocr": ({"id": "ocr_1", "text": "φA  A×B×t", "bbox": (10, 10, 90, 24)},), "geometry": {"holes": (), "links": (), "scale": {}, "spatial": ()}},),
    )
    assert order["pages"][0]["page_role"] == "order_form"
    assert drawing["pages"][0]["page_role"] == "drawing"
    assert template["pages"][0]["page_role"] == "parametric_template"
    assert "diameter_mm" not in template["pages"][0].get("holes", ())


def test_unresolvable_link_is_dropped_from_the_page():
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    live = {
        "type": "annotates",
        "ocr_ref": "ocr_001",
        "geometry_refs": ("ink_hole_001",),
        "via": "leader_line",
    }
    ghost = {
        "type": "annotates",
        "ocr_ref": "ocr_ghost",
        "geometry_refs": ("ghost_hole",),
        "via": "leader_line",
    }
    out = call(
        "evidence.assemble",
        document_id="drop",
        pages=(
            {
                "ocr": ({"id": "ocr_001", "text": "φ12", "bbox": (40, 8, 72, 26)},),
                "geometry": {"holes": (hole,), "links": (live, ghost), "scale": {}, "spatial": (), "outline": None},
            },
        ),
    )
    refs = tuple((link.get("ocr_ref"), tuple(link.get("geometry_refs") or ())) for link in out["pages"][0]["links"])
    assert ("ocr_001", ("ink_hole_001",)) in refs
    assert all(link.get("ocr_ref") != "ocr_ghost" for link in out["pages"][0]["links"])


def test_every_assembled_item_carries_page_id_and_ocr_language():
    """§4.4 — every item: id · page_id · location · source · confidence · provenance."""
    out = call(
        "evidence.assemble",
        document_id="stamp",
        pages=(
            {
                "ocr": ({"text": "穴は13φ", "bbox": (10, 10, 80, 24)},),
                "geometry": {
                    "holes": ({"center": (50.0, 80.0), "radius_px": 10.0},),
                    "links": (),
                    "scale": {},
                    "spatial": (),
                    "outline": None,
                },
            },
        ),
    )
    page = out["pages"][0]
    page_id = page["page_id"]
    assert page["ocr"][0]["page_id"] == page_id
    assert page["ocr"][0]["language"] == "ja"
    assert page["ocr"][0]["bbox"]
    assert page["holes"][0]["page_id"] == page_id
    assert page["page_notes"][0]["page_id"] == page_id
    assert page["page_notes"][0]["scope"] == "sheet"


def test_gauge_and_material_are_sheet_scoped_page_notes():
    """§4.4 — 穴は13φ, t3.2, and the material row belong to every part on the page."""
    out = call(
        "evidence.assemble",
        document_id="notes",
        pages=(
            {
                "ocr": (
                    {"id": "ocr_t", "text": "t3.2", "bbox": (10, 10, 40, 24)},
                    {"id": "ocr_m", "text": "材質 SPHC", "bbox": (50, 10, 120, 24)},
                    {"id": "ocr_d", "text": "4-φ12", "bbox": (10, 40, 60, 54)},
                ),
                "geometry": {"holes": (), "links": (), "scale": {}, "spatial": (), "outline": None},
            },
        ),
    )
    notes = {note["id"]: note for note in out["pages"][0]["page_notes"]}
    assert "ocr_t" in notes
    assert "ocr_m" in notes
    assert notes["ocr_t"]["scope"] == "sheet"
    assert "ocr_d" not in notes


def test_spatial_relations_expose_members_from_geometry_refs():
    """§4.4 page block — spatial is a relation list with members, never the Stage 3 dict."""
    out = call(
        "evidence.assemble",
        document_id="spatial",
        pages=(
            {
                "ocr": (),
                "geometry": {
                    "holes": (),
                    "links": (),
                    "scale": {},
                    "spatial": {
                        "relations": (
                            {
                                "type": "rectangular_arrangement",
                                "geometry_refs": ("ink_hole_001", "ink_hole_002", "ink_hole_003", "ink_hole_004"),
                            },
                        ),
                        "lines": (),
                        "vanishing": (),
                    },
                    "outline": None,
                },
            },
        ),
    )
    spatial = out["pages"][0]["spatial"]
    assert spatial[0]["type"] == "rectangular_arrangement"
    assert spatial[0]["members"] == ("ink_hole_001", "ink_hole_002", "ink_hole_003", "ink_hole_004")


def test_price_annotation_is_never_a_driving_diameter():
    """§4A.3 — handwritten prices must never be parsed as a dimension."""
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    ocr = {"id": "ocr_yen", "text": "φ12 円", "bbox": (40, 8, 90, 26)}
    link = {
        "type": "annotates",
        "ocr_ref": "ocr_yen",
        "geometry_refs": ("ink_hole_001",),
        "via": "leader_line",
    }
    out = call(
        "evidence.assemble",
        document_id="price",
        pages=(
            {
                "ocr": (ocr,),
                "geometry": {"holes": (hole,), "links": (link,), "scale": {}, "spatial": (), "outline": None},
            },
        ),
    )
    assert "diameter_mm" not in out["pages"][0]["holes"][0]


def test_remaining_page_roles_are_classified_from_the_sheet_text():
    cases = (
        ("送付状", "cover_sheet"),
        ("From: Subject:", "email_print"),
        ("加工パス NCプログラム", "cam_screenshot"),
        ("パターン作図", "cam_screenshot"),
        ("曲げ表", "spec_table"),
        ("SHEET 1 OF 3", "continuation"),
        ("写真", "photo"),
    )
    for text, role in cases:
        out = call(
            "evidence.assemble",
            document_id="roles",
            pages=({"ocr": ({"id": "ocr_1", "text": text, "bbox": (10, 10, 80, 24)},), "geometry": {"holes": (), "links": (), "scale": {}, "spatial": ()}},),
        )
        assert out["pages"][0]["page_role"] == role, text


def test_highlighter_and_red_carry_page_id_and_never_change_a_number():
    hole = {"id": "ink_hole_001", "center": (50.0, 80.0), "radius_px": 10.0}
    out = call(
        "evidence.assemble",
        document_id="colour",
        pages=(
            {
                "ocr": ({"id": "ocr_1", "text": "143", "bbox": (10, 10, 40, 24)},),
                "geometry": {
                    "holes": (hole,),
                    "links": (),
                    "scale": {},
                    "spatial": (),
                    "annotations": {
                        "annotations": (
                            {"type": "customer_emphasis", "colour": "yellow", "bbox": (8, 8, 42, 26), "covers": ("ocr_1",)},
                            {"type": "revision_marking", "colour": "red", "bbox": (8, 40, 42, 58), "covers": ("ocr_ghost",)},
                        ),
                    },
                },
            },
        ),
    )
    page = out["pages"][0]
    assert page["holes"][0].get("diameter_mm") is None
    assert "diameter_mm" not in page["holes"][0]
    anns = page["annotations"]
    assert anns[0]["page_id"] == page["page_id"]
    assert anns[0]["covers"] == ("ocr_1",)
    assert anns[1]["covers"] == ()
