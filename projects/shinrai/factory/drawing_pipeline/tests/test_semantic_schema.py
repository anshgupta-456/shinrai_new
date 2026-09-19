"""§7.3 — the response schema has no coordinate field. A prompt rule is not enough."""
from __future__ import annotations

from drawing_pipeline.semantic import call

FORBIDDEN = {
    "bbox",
    "center",
    "points",
    "x",
    "y",
    "cx",
    "cy",
    "width_px",
    "height_px",
    "radius_px",
    "diameter_mm",
}


def _property_names(schema):
    props = (schema.get("properties") or {})
    items = ((props.get("features") or {}).get("items") or {})
    inner = items.get("properties") or {}
    return set(props) | set(inner) | set(schema)


def test_schema_has_no_coordinate_field():
    schema = call("semantic.schema")
    assert _property_names(schema).isdisjoint(FORBIDDEN)
    assert "features" in (schema.get("properties") or {})
    inner = ((schema.get("properties") or {}).get("features") or {}).get("items") or {}
    names = set((inner.get("properties") or {}))
    assert "feature_type" in names
    assert "geometry_refs" in names
    assert "linked_ocr" in names
    assert "role" in names
    assert set((inner["properties"]["role"].get("enum") or ())) >= {
        "width",
        "height",
        "thickness",
        "feature",
    }


def test_a_bbox_field_on_the_schema_is_a_mutant():
    schema = call("semantic.schema")
    mutant = {
        **schema,
        "properties": {
            **(schema.get("properties") or {}),
            "bbox": {"type": "array"},
        },
    }
    assert not _property_names(mutant).isdisjoint(FORBIDDEN)
    assert _property_names(schema).isdisjoint(FORBIDDEN)
