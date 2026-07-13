"""EUD parse tolerance + EUD → SketchIR conversion (the trust boundary)."""
from __future__ import annotations

from eud import parse_eud
from eud_to_sketchir import eud_to_sketchir_dict


# ── parse_eud: a single null field must never collapse a good understanding ──

def _rich_payload(**overrides):
    data = {
        "document_type": "engineering_drawing",
        "units": "mm",
        "part_family": "plate",
        "views": [
            {"kind": "front", "page": 1, "role": "primary_profile", "confidence": 0.95}
        ],
        "geometry": {
            "part_family": "plate",
            "primary_view": "front",
            "entities": [{"id": "plate", "kind": "rect", "role": "profile", "confidence": 0.99}],
        },
        "dimensions": [
            {"raw": "80", "kind": "linear", "value": 80, "target": "plate.w", "source": "printed"},
            {"raw": "50", "kind": "linear", "value": 50, "target": "plate.h", "source": "printed"},
        ],
        "feature_confidence": [{"feature": "plate", "confidence": 0.99}],
        "confidence": 0.94,
    }
    data.update(overrides)
    return data


def test_parse_eud_tolerates_null_title_block():
    """The bug: a VLM `"title_block": null` collapsed the whole EUD to salvage."""
    eud = parse_eud(_rich_payload(title_block=None))
    # rich content survived — NOT the 5-field salvage stub
    assert eud.part_family == "plate"
    assert len(eud.views) == 1
    assert len(eud.geometry.entities) == 1
    assert len(eud.dimensions) == 2
    # title_block became the default object, not None
    assert eud.title_block is not None
    # and no partial-salvage ambiguity was injected
    assert not any(a.code == "eud_partial" for a in eud.ambiguities)


def test_parse_eud_tolerates_null_container_fields():
    eud = parse_eud(_rich_payload(views=None, annotations=None, revision_notes=None))
    assert eud.views == []
    assert eud.annotations == []
    assert eud.revision_notes == []
    assert not any(a.code == "eud_partial" for a in eud.ambiguities)


def test_parse_eud_strips_null_list_elements():
    eud = parse_eud(_rich_payload(dimensions=[
        {"raw": "80", "kind": "linear", "value": 80, "target": "plate.w", "source": "printed"},
        None,
    ]))
    assert len(eud.dimensions) == 1


def test_parse_eud_non_dict_is_soft_not_crash():
    eud = parse_eud("not a document")
    assert eud.confidence == 0.0
    assert any(a.code == "eud_unparseable" for a in eud.ambiguities)


# ── eud_to_sketchir: the trust boundary ──

def test_eud_to_sketchir_carries_topology():
    ir = eud_to_sketchir_dict(parse_eud(_rich_payload()))
    kinds = [e.get("kind") for e in ir["entities"]]
    assert "rect" in kinds
    assert ir["metadata"]["source_stage"] == "eud"
    assert ir["metadata"]["eud_part_family"] == "plate"


def test_eud_to_sketchir_synthesizes_extrude_from_thickness():
    payload = _rich_payload(dimensions=[
        {"raw": "80", "kind": "linear", "value": 80, "target": "plate.w", "source": "printed"},
        {"raw": "50", "kind": "linear", "value": 50, "target": "plate.h", "source": "printed"},
        {"raw": "t5", "kind": "thickness", "value": 5, "target": "plate", "source": "printed"},
    ])
    ir = eud_to_sketchir_dict(parse_eud(payload))
    extrudes = [o for o in ir["ops"] if o.get("kind") == "extrude"]
    assert extrudes, "a real thickness reading should synthesize an extrude op"
    assert extrudes[0]["height"] == 5


def test_eud_to_sketchir_no_extrude_without_thickness():
    ir = eud_to_sketchir_dict(parse_eud(_rich_payload()))
    assert not [o for o in ir["ops"] if o.get("kind") == "extrude"]


def test_eud_to_sketchir_hole_becomes_feature():
    payload = _rich_payload()
    payload["geometry"]["entities"].append(
        {"id": "h1", "kind": "hole", "role": "hole", "confidence": 0.97}
    )
    payload["dimensions"].append(
        {"raw": "Ø10", "kind": "diameter", "value": 10, "target": "h1", "source": "printed"}
    )
    ir = eud_to_sketchir_dict(parse_eud(payload))
    holes = [f for f in ir["features"] if f.get("kind") == "hole"]
    assert holes
    # P1.1: the model's read diameter is carried onto the hole (not left in dimensions[]).
    assert holes[0].get("diameter") == 10


def test_eud_to_sketchir_hole_diameter_survives_parse_scrub():
    """With the diameter attached, parse_sketch_ir must NOT scrub the hole
    (this was the measured hole_count=0% image-only)."""
    from factory_kernel.ir import parse_sketch_ir  # local import: kernel only needed here

    payload = _rich_payload()
    payload["geometry"]["entities"].append(
        {"id": "h1", "kind": "hole", "role": "hole", "confidence": 0.97}
    )
    payload["dimensions"].append(
        {"raw": "Ø10", "kind": "diameter", "value": 10, "target": "h1", "source": "printed"}
    )
    ir = eud_to_sketchir_dict(parse_eud(payload))
    parsed = parse_sketch_ir(ir)
    assert parsed.ir is not None
    assert any(f.kind == "hole" and f.diameter == 10 for f in parsed.ir.features)


def test_eud_to_sketchir_radius_target_doubles_to_diameter():
    payload = _rich_payload()
    payload["geometry"]["entities"].append(
        {"id": "h1", "kind": "hole", "role": "hole", "confidence": 0.9}
    )
    payload["dimensions"].append(
        {"raw": "R4", "kind": "radius", "value": 4, "target": "h1", "source": "printed"}
    )
    ir = eud_to_sketchir_dict(parse_eud(payload))
    holes = [f for f in ir["features"] if f.get("kind") == "hole"]
    assert holes and holes[0].get("diameter") == 8  # R4 → Ø8


def test_eud_to_sketchir_modify_dimension_is_review_blocking():
    """A handwritten measurement change must STOP for review, never silently overwrite."""
    payload = _rich_payload(handwritten_notes=[
        {"raw": "Increase Ø10 to Ø12", "operation": "modify_dimension",
         "target": "h1", "params": {"from": 10, "to": 12}, "confidence": 0.9}
    ])
    ir = eud_to_sketchir_dict(parse_eud(payload))
    codes = [c.get("code") for c in ir["clarify"]]
    assert "dimension_conflict" in codes
    # and the raw pen text is preserved as a correction annotation, not dropped
    corrections = [a for a in ir["annotations"] if a.get("kind") == "correction"]
    assert any("Ø12" in (a.get("text") or "") for a in corrections)


def test_eud_to_sketchir_low_feature_confidence_clarifies():
    payload = _rich_payload(feature_confidence=[{"feature": "slot", "confidence": 0.3}])
    ir = eud_to_sketchir_dict(parse_eud(payload))
    assert any("low_confidence" in (c.get("code") or "") for c in ir["clarify"])


# ── Phase 3: constraint-graph bridge (gated, falls back to direct) ──

def test_eud_to_sketchir_dict_accepts_ocr_text_default_direct():
    """Default (gate off) still uses the direct converter and the new ocr_text arg works."""
    ir = eud_to_sketchir_dict(parse_eud(_rich_payload()), "plate 80 x 50")
    assert ir["metadata"]["source_stage"] == "eud"
    assert ir["entities"]


def test_eud_to_sketchir_via_constraints_is_graceful():
    """The bridge returns a valid IR or None (fallback) — never crashes."""
    from eud_to_sketchir import eud_to_sketchir_via_constraints

    ir = eud_to_sketchir_via_constraints(parse_eud(_rich_payload()), "plate 80 50 t=6")
    assert ir is None or (isinstance(ir, dict) and ir.get("entities") is not None)


def test_eud_to_sketchir_dict_constraints_gate(monkeypatch):
    """With the gate on, source_stage flips to eud_constraints when the solver succeeds
    (else falls back to direct 'eud' — either is acceptable, never a crash)."""
    monkeypatch.setenv("FACTORY_EUD_CONSTRAINTS", "1")
    ir = eud_to_sketchir_dict(parse_eud(_rich_payload()), "plate 80 x 50 t=6")
    assert ir["metadata"]["source_stage"] in ("eud", "eud_constraints")
    assert isinstance(ir.get("entities"), list)


def test_eud_to_sketchir_preserves_uncertain_hole():
    """P1.3: a hole with no diameter surfaces as a per-feature needs_review clarify +
    metadata, not a silent drop."""
    payload = _rich_payload()
    payload["geometry"]["entities"].append(
        {"id": "hX", "kind": "hole", "role": "hole", "confidence": 0.5}
    )  # no diameter dimension for hX
    ir = eud_to_sketchir_dict(parse_eud(payload))
    assert any((c.get("code") or "").startswith("hole_diameter_") for c in ir["clarify"])
    uncertain = ir["metadata"].get("eud_uncertain_features") or []
    assert any(u.get("status") == "needs_review" for u in uncertain)


# ── Phase 4: engineering-annotation enricher (material / tolerance / intent from OCR) ──

def test_enrich_eud_from_ocr_material_tol_intent():
    from eng_annotations import enrich_eud_from_ocr

    eud = parse_eud({"part_family": "plate"})
    enrich_eud_from_ocr(eud, "MATERIAL: SS316  TOL: 0.1  Deburr all edges")
    assert eud.material == "SS316"
    assert any((a.kind or "") == "tolerance" and "0.1" in a.raw for a in eud.annotations)
    assert any((n.operation or "") == "deburr" for n in eud.handwritten_notes)


def test_enrich_eud_from_ocr_does_not_overwrite_model_material():
    from eng_annotations import enrich_eud_from_ocr

    eud = parse_eud({"part_family": "plate", "material": "A5052"})
    enrich_eud_from_ocr(eud, "MATERIAL: SS316")
    assert eud.material == "A5052"  # the model's own reading is never overwritten
