"""§4.4 / #1 — ids mint, references resolve, unresolvable refs drop."""
from __future__ import annotations

from drawing_pipeline.evidence import call


def test_ids_mint_with_kind_and_index():
    assert call("provenance.mint", "ocr", 1) == "ocr_001"
    assert call("provenance.mint", "ink_hole", 12) == "ink_hole_012"


def test_resolve_keeps_only_ids_that_exist():
    index = call(
        "provenance.index",
        {
            "document_id": "job",
            "pages": (
                {
                    "page_id": "page_001",
                    "ocr": ({"id": "ocr_001"},),
                    "holes": ({"id": "ink_hole_001"},),
                    "page_notes": (),
                    "geometry": {},
                    "scale": {},
                    "spatial": (),
                    "links": (),
                },
            ),
            "parts": (),
        },
    )
    assert "ocr_001" in index
    assert "ink_hole_001" in index
    assert call("provenance.resolve", index, ("ocr_001", "ocr_ghost")) == ("ocr_001",)


def test_unresolvable_refs_drop_and_an_empty_feature_does_not_survive():
    index = {"ocr_001": {"id": "ocr_001"}, "ink_hole_001": {"id": "ink_hole_001"}}
    features = (
        {
            "feature_type": "hole",
            "geometry_refs": ("ink_hole_001", "ghost_hole"),
            "linked_ocr": ("ocr_001", "ocr_ghost"),
        },
        {
            "feature_type": "invented",
            "geometry_refs": ("ghost_hole",),
            "linked_ocr": ("ocr_ghost",),
        },
    )
    kept = call("provenance.drop_unresolvable", features, index)
    assert len(kept) == 1
    assert kept[0]["geometry_refs"] == ("ink_hole_001",)
    assert kept[0]["linked_ocr"] == ("ocr_001",)
