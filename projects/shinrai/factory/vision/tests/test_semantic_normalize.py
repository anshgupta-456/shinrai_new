"""Vision normalization carries the full engineering-feature vocabulary.

Guards the fix to ``extract_sketch._normalize_vision_ir`` (which historically
flattened every feature to ``hole`` and dropped fillets/chamfer/angle dims) and
the EUD → SketchIR carry path.
"""
from __future__ import annotations

from extract_sketch import _normalize_vision_ir
from factory_kernel.ir import parse_sketch_ir


def _base():
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120, "height": 80}],
        "dimensions": [],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }


def test_counterbore_not_flattened_to_hole():
    data = _base()
    data["features"] = [{"feature_type": "counterbore", "id": "cb1", "center": [30, 40],
                         "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}]
    norm = _normalize_vision_ir(data)
    kinds = [(f.get("kind"), f.get("feature_type")) for f in norm["features"]]
    assert ("feature", "counterbore") in kinds
    assert parse_sketch_ir(norm).ok


def test_kind_semantic_feature_carried():
    data = _base()
    data["features"] = [{"kind": "slot", "id": "s1", "center": [60, 40],
                         "params": {"length": 30, "width": 8}}]
    norm = _normalize_vision_ir(data)
    assert any(f.get("feature_type") == "slot" for f in norm["features"])


def test_plain_hole_still_a_hole():
    data = _base()
    data["features"] = [{"kind": "hole", "id": "h1", "center": [30, 40], "diameter": 7}]
    norm = _normalize_vision_ir(data)
    assert norm["features"][0]["kind"] == "hole"


def test_bare_corner_radius_arc_becomes_fillet_feature():
    data = _base()
    data["entities"].append({"kind": "arc", "id": "r1", "radius": 5})  # no sweep angles
    norm = _normalize_vision_ir(data)
    assert any(f.get("feature_type") == "fillet" for f in norm["features"])
    # the incomplete arc is not kept as a broken entity
    assert not any(e.get("kind") == "arc" for e in norm["entities"])


def test_angle_dimension_carried_as_semantic():
    data = _base()
    data["dimensions"] = [{"type": "angular", "id": "a1", "value": 45, "target": "c1"}]
    norm = _normalize_vision_ir(data)
    dim = norm["dimensions"][0]
    assert dim["type"] == "dimension" and dim["dim_type"] == "angular"


def test_relationships_and_manufacturing_pass_through():
    data = _base()
    data["relationships"] = [{"id": "r1", "type": "symmetric", "members": ["h1", "h2"]}]
    data["manufacturing"] = {"material": "SPHC", "thread_specs": ["M8"]}
    norm = _normalize_vision_ir(data)
    ir = parse_sketch_ir(norm).ir
    assert ir.relationships and ir.relationships[0].type == "symmetric"
    assert ir.manufacturing.material == "SPHC"


def test_eud_carries_feature_and_relationships():
    from eud import parse_eud
    from eud_to_sketchir import eud_to_sketchir_dict

    eud = parse_eud({
        "units": "mm",
        "part_family": "plate",
        "geometry": {
            "part_family": "plate",
            "primary_view": "front",
            "entities": [
                {"id": "plate", "kind": "rect", "role": "profile"},
                {"id": "cb1", "kind": "counterbore", "feature_type": "counterbore", "role": "hole",
                 "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}, "center": [30, 40]},
            ],
            "relationships": [{"type": "symmetric", "members": ["cb1"]}],
        },
        "dimensions": [
            {"kind": "linear", "value": 120, "target": "plate"},
            {"kind": "angle", "value": 45, "target": "cb1"},
        ],
        "material": "SPHC",
    })
    out = eud_to_sketchir_dict(eud)
    # counterbore carried as a semantic feature, angle carried as a semantic dim
    assert any((f.get("feature_type") or "").lower() == "counterbore" for f in out.get("features") or [])
    assert any((d.get("dim_type") or "") == "angular" for d in out.get("dimensions") or [])
    assert out.get("relationships")
    assert (out.get("manufacturing") or {}).get("material") == "SPHC"
