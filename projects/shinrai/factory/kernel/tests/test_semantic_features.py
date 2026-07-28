"""Semantic engineering-feature vocabulary — carry, realize, and honest gating.

Covers the expansion from dimension-centric extraction to engineering-drawing
understanding: open Feature/Dimension unions, relationships[], the typed
manufacturing block, deterministic realization of the tractable feature subset,
and the verify honesty gate (unrealized structural feature blocks quote-ready;
cosmetic edge features surface as advisories).
"""
from __future__ import annotations

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.engineering_ir import (
    VERIFIED,
    build_envelope,
    transition,
    validate_job,
    validated_projection,
)
from factory_kernel.ir import SemanticDimension, SemanticFeature, parse_sketch_ir
from factory_kernel.resolve import resolve
from factory_kernel.verify import verify_sketch_ir


def _plate(features=None, dimensions=None, relationships=None, manufacturing=None, height=6):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120, "height": 80}],
        "dimensions": dimensions or [],
        "features": features or [],
        "relationships": relationships or [],
        "manufacturing": manufacturing or {},
        "ops": [{"kind": "extrude", "profile": "plate", "height": height}],
    }


# ── carry, never reject ──────────────────────────────────────────────────────

def test_unknown_feature_kind_is_carried_not_rejected():
    data = _plate(features=[{"kind": "counterbore", "id": "cb1", "center": [30, 40],
                             "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}])
    result = parse_sketch_ir(data)
    assert result.ok, result.errors
    feats = result.ir.features
    assert any(isinstance(f, SemanticFeature) and f.feature_type == "counterbore" for f in feats)


def test_semantic_dimension_is_carried():
    data = _plate(dimensions=[{"type": "angular", "id": "a1", "value": 45, "target": "c1"}])
    result = parse_sketch_ir(data)
    assert result.ok, result.errors
    dims = result.ir.dimensions
    assert any(isinstance(d, SemanticDimension) and d.dim_type == "angular" for d in dims)


def test_relationships_and_manufacturing_parse():
    data = _plate(
        features=[{"kind": "hole", "id": "h1", "center": [30, 40], "diameter": 7}],
        relationships=[{"id": "r1", "type": "symmetric", "members": ["h1", "h2"], "confidence": 0.8}],
        manufacturing={"material": "SPHC", "thread_specs": ["M8"], "surface_finish": "Ra3.2"},
    )
    ir = parse_sketch_ir(data).ir
    assert ir.relationships[0].type == "symmetric"
    assert ir.manufacturing.material == "SPHC"
    assert ir.manufacturing.thread_specs == ["M8"]


def test_low_confidence_feature_kept_as_proposed_not_removed():
    data = _plate(features=[{"kind": "feature", "id": "f1", "feature_type": "keyway",
                             "confidence": 0.2, "params": {}}])
    ir = parse_sketch_ir(data).ir
    kept = [f for f in ir.features if isinstance(f, SemanticFeature)]
    assert kept and kept[0].status == "proposed"


# ── realize in CAD ───────────────────────────────────────────────────────────

def test_counterbore_realized_in_cadquery_and_openscad():
    data = _plate(features=[{"kind": "feature", "id": "cb1", "feature_type": "counterbore",
                             "center": [30, 40],
                             "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}])
    ir = parse_sketch_ir(data).ir
    assert "cboreHole" in emit_cadquery(ir)
    assert emit_openscad(ir).count("cylinder") >= 2  # through + recess
    model = resolve(ir)
    assert model.semantic_features and model.semantic_features[0].realized


def test_slot_realized_as_cut():
    data = _plate(features=[{"kind": "feature", "id": "s1", "feature_type": "slot",
                             "center": [60, 40], "params": {"length": 30, "width": 8}}])
    ir = parse_sketch_ir(data).ir
    assert "slot2D" in emit_cadquery(ir)
    assert "hull()" in emit_openscad(ir)


def test_pocket_realized_blind():
    data = _plate(features=[{"kind": "feature", "id": "p1", "feature_type": "pocket",
                             "center": [60, 40], "params": {"width": 20, "height": 15, "depth": 2}}])
    ir = parse_sketch_ir(data).ir
    assert "cutBlind" in emit_cadquery(ir)


# ── honest gating ────────────────────────────────────────────────────────────

def test_realized_feature_passes_verify():
    data = _plate(features=[{"kind": "feature", "id": "cb1", "feature_type": "counterbore",
                             "center": [30, 40],
                             "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}])
    report = verify_sketch_ir(parse_sketch_ir(data).ir, ocr_text="SPHC plate 座ぐり")
    assert report.ok
    assert not any(i.code == "unrealized_feature" for i in report.issues)


def test_unrealized_structural_feature_blocks_quote_ready():
    # counterbore with no params → cannot be built → structural gap → hard block
    data = _plate(features=[{"kind": "feature", "id": "cb1", "feature_type": "counterbore",
                             "center": [30, 40], "params": {}}])
    report = verify_sketch_ir(parse_sketch_ir(data).ir, ocr_text="counterbore")
    assert not report.ok
    issue = next(i for i in report.issues if i.code == "unrealized_feature")
    assert issue.severity == "error"


def test_cosmetic_feature_warns_not_blocks():
    data = _plate(features=[{"kind": "feature", "id": "c1", "feature_type": "chamfer",
                             "params": {"distance": 5, "angle": 45}}])
    report = verify_sketch_ir(parse_sketch_ir(data).ir, ocr_text="C5 chamfer")
    assert report.ok  # cosmetic → does not hard-block
    issue = next(i for i in report.issues if i.code == "unrealized_feature")
    assert issue.severity == "warn"


def test_semantic_slot_satisfies_slot_keyword_gate():
    # A drawing with slot text AND a modeled slot feature must NOT trip complex_drawing.
    data = _plate(features=[{"kind": "feature", "id": "s1", "feature_type": "slot",
                             "center": [60, 40], "params": {"length": 30, "width": 8}}])
    report = verify_sketch_ir(parse_sketch_ir(data).ir, ocr_text="plate with 長穴 slot")
    assert not any(i.code == "complex_drawing" for i in report.issues)


# ── HITL envelope integration ────────────────────────────────────────────────

def test_envelope_tracks_semantic_feature_with_provenance():
    data = _plate(features=[{"kind": "feature", "id": "cb1", "feature_type": "counterbore",
                             "center": [30, 40], "confidence": 0.7, "source": "vlm",
                             "bbox": [0.7, 0.4, 0.8, 0.5], "linked_dimensions": ["d1"],
                             "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}])
    ir = parse_sketch_ir(data).ir.model_dump()
    env = build_envelope(ir)
    el = env["elements"]["feature:cb1"]
    assert el["type"] == "counterbore"
    assert el["confidence"] == 0.7 and el["source"] == "vlm"
    assert el["location"] == [0.7, 0.4, 0.8, 0.5]
    assert el["linked_dimensions"] == ["d1"]


def test_validated_projection_keeps_verified_semantic_feature():
    data = _plate(features=[{"kind": "feature", "id": "cb1", "feature_type": "counterbore",
                             "center": [30, 40],
                             "params": {"thru_dia": 6.6, "cbore_dia": 11, "cbore_depth": 5}}])
    ir = parse_sketch_ir(data).ir.model_dump()
    env = build_envelope(ir)
    for key in list(env["elements"]):
        transition(env, key, VERIFIED, actor="op")
    validate_job(env, actor="op")
    projected = validated_projection(env)
    assert any(f.get("feature_type") == "counterbore" for f in projected["features"])
