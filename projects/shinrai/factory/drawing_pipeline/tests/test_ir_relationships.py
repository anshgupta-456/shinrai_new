"""Stage 6 relationships: spatial evidence plus Stage 5 proposals. Members are ids."""
from __future__ import annotations

from drawing_pipeline.ir import call


def _pkg(spatial, holes=None, features=()):
    holes = holes or tuple({"id": hid} for hid in ("h1", "h2", "h3", "h4"))
    return {
        "pages": (
            {
                "page_id": "page_001",
                "ocr": (),
                "holes": holes,
                "page_notes": (),
                "geometry": {},
                "scale": {},
                "spatial": spatial,
                "links": (),
            },
        )
    }, features


def test_rectangular_arrangement_becomes_one_relationship():
    pkg, _f = _pkg(
        ({"type": "rectangular_arrangement", "members": ("h1", "h2", "h3", "h4")},)
    )
    rels = call("ir.relationships", pkg, features=())
    assert len(rels) == 1
    assert rels[0]["kind"] == "relationship"
    assert rels[0]["type"] == "rectangular_arrangement"
    assert rels[0]["members"] == ("h1", "h2", "h3", "h4")
    assert rels[0]["source"] == "spatial"


def test_concentric_member_dicts_unwrap_to_ids():
    pkg, _f = _pkg(
        (
            {
                "type": "concentric",
                "members": ({"id": "h1", "angle_deg": 0.0}, {"id": "h2", "angle_deg": 180.0}),
            },
        ),
        holes=({"id": "h1"}, {"id": "h2"}),
    )
    rels = call("ir.relationships", pkg)
    assert rels[0]["members"] == ("h1", "h2")
    assert rels[0]["geometry_refs"] == ("h1", "h2")


def test_unknown_relationship_type_survives():
    pkg, _f = _pkg(({"type": "foo_relation", "members": ("h1", "h2")},), holes=({"id": "h1"}, {"id": "h2"}))
    rels = call("ir.relationships", pkg)
    assert rels[0]["type"] == "foo_relation"


def test_hole_pattern_is_not_rewritten_as_a_relationship():
    pkg, features = _pkg(
        ({"type": "rectangular_arrangement", "members": ("h1", "h2", "h3", "h4")},),
        features=(
            {
                "feature_type": "hole_pattern",
                "count": 4,
                "geometry_refs": ("h1", "h2", "h3", "h4"),
                "linked_ocr": ("ocr_001",),
            },
        ),
    )
    rels = call("ir.relationships", pkg, features=features)
    types = tuple(item["type"] for item in rels)
    assert "hole_pattern" not in types
    assert "rectangular_arrangement" in types


def test_stage5_concentric_proposal_is_added():
    pkg, features = _pkg(
        (),
        holes=({"id": "h1"}, {"id": "h2"}),
        features=({"feature_type": "concentric", "geometry_refs": ("h1", "h2")},),
    )
    rels = call("ir.relationships", pkg, features=features)
    assert rels
    assert rels[0]["type"] == "concentric"
    assert rels[0]["members"] == ("h1", "h2")
    assert rels[0]["source"] != "spatial"
