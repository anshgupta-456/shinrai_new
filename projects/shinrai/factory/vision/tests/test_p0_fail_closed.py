"""P0 fail-closed defects from CADIMPROVEMENTPLAN20260828 §3.

Every case here is the same shape of bug: an uncertainty the pipeline HAD and then
dropped on the floor. Sacred invariant #3 says missing / occluded / conflicting must
become a clarify, never a silent value — these are the paths where it did not.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Self-contained path setup, so this file runs alone and not only when whichever
# alphabetically-earlier test happened to insert the path first.
VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from eud import parse_eud
from eud_to_sketchir import eud_to_sketchir_dict
from extract_eud_multipass import assemble_feature_confidence


def _payload(**overrides):
    data = {
        "document_type": "engineering_drawing",
        "units": "mm",
        "part_family": "plate",
        "geometry": {
            "part_family": "plate",
            "primary_view": "front",
            "entities": [{"id": "plate", "kind": "rect", "role": "profile", "confidence": 0.99}],
        },
        "dimensions": [
            {"raw": "80", "kind": "linear", "value": 80, "target": "plate.w", "source": "printed"},
            {"raw": "50", "kind": "linear", "value": 50, "target": "plate.h", "source": "printed"},
        ],
        "confidence": 0.94,
    }
    data.update(overrides)
    return data


# ── §3.1b — a feature the model itself scored 0.0 must still clarify ────────────

def test_zero_confidence_feature_raises_its_low_confidence_clarify():
    """`if fc.confidence and fc.confidence < LOW` — 0.0 is falsy, so the WORST reading
    the model can report was the one reading that never asked for review."""
    ir = eud_to_sketchir_dict(
        parse_eud(_payload(feature_confidence=[{"feature": "slot", "confidence": 0.0}]))
    )
    assert any("low_confidence" in (c.get("code") or "") for c in ir["clarify"]), (
        "a 0.0-confidence feature must clarify — it is the strongest signal of doubt there is"
    )


def test_absent_confidence_is_unknown_and_still_clarifies():
    """Omitted is not the same as confident. It is the same as unknown, which is review."""
    ir = eud_to_sketchir_dict(
        parse_eud(_payload(feature_confidence=[{"feature": "slot"}]))
    )
    assert any("low_confidence" in (c.get("code") or "") for c in ir["clarify"])


def test_a_confident_feature_does_not_clarify():
    """The other direction, so the guard cannot pass by clarifying everything."""
    ir = eud_to_sketchir_dict(
        parse_eud(_payload(feature_confidence=[{"feature": "plate", "confidence": 0.97}]))
    )
    assert not any("low_confidence" in (c.get("code") or "") for c in ir["clarify"])


# ── §3.1a — a 0.0 feature must LOWER the document minimum, not vanish from it ───

def test_zero_confidence_feature_lowers_the_document_minimum():
    """`min(f for f in fc if f["confidence"])` filtered 0.0 out of its own minimum, so
    one unreadable feature beside good ones reported the good number."""
    eud = parse_eud(
        _payload(feature_confidence=[
            {"feature": "plate", "confidence": 0.9},
            {"feature": "slot", "confidence": 0.0},
        ])
    )
    assert eud.min_feature_confidence() == 0.0


def test_unknown_confidence_is_not_read_as_perfect_or_dropped():
    eud = parse_eud(
        _payload(feature_confidence=[
            {"feature": "plate", "confidence": 0.9},
            {"feature": "slot"},
        ])
    )
    assert eud.min_feature_confidence() == 0.0, "unknown must not report the good number"


# ── §3.1a — the assembly minimum that excluded its own worst member ─────────────

def test_zero_confidence_feature_is_in_the_document_minimum():
    """`min(f for f in fc if f["confidence"])` filtered 0.0 out of its own minimum."""
    fc, doc, basis = assemble_feature_confidence([
        {"id": "plate", "confidence": 0.9},
        {"id": "slot", "confidence": 0.0},
    ])
    assert doc == 0.0, "a feature scored 0.0 must set the floor, not vanish from it"
    assert "min per-feature" in basis


def test_omitted_confidence_is_unknown_not_a_claimed_zero():
    """`e.get("confidence") or 0.0` reported silence as a reading of zero."""
    fc, doc, basis = assemble_feature_confidence([
        {"id": "plate", "confidence": 0.9},
        {"id": "slot"},
    ])
    assert [f["confidence"] for f in fc] == [0.9, None], "unknown must stay unknown"
    assert doc == 0.0, "unknown floors the document"
    assert "unknown confidence" in basis and "slot" in basis


def test_all_known_confidences_report_the_real_minimum():
    """The other direction: the fix must not floor every document to zero."""
    fc, doc, basis = assemble_feature_confidence([
        {"id": "plate", "confidence": 0.9},
        {"id": "hole", "confidence": 0.72},
    ])
    assert doc == 0.72
    assert "unknown" not in basis


def test_no_scored_features_is_zero_and_says_so():
    fc, doc, basis = assemble_feature_confidence([])
    assert (fc, doc) == ([], 0.0)
    assert basis == "no features scored"


# ── §3.3 — a read number must not land on the wrong feature ─────────────────────

def _with_feature(kind: str, ftype: str = ""):
    """A drawing with exactly one non-hole semantic carrier and one untargeted φ."""
    ent = {"id": "f1", "kind": kind, "role": "feature", "confidence": 0.9}
    if ftype:
        ent["feature_type"] = ftype
    return _payload(
        geometry={
            "part_family": "plate",
            "primary_view": "front",
            "entities": [
                {"id": "plate", "kind": "rect", "role": "profile", "confidence": 0.95},
                ent,
            ],
        },
        dimensions=[{"raw": "Ø12", "kind": "diameter", "value": 12, "source": "printed"}],
    )


def test_a_lone_chamfer_does_not_absorb_an_untargeted_diameter():
    """The fallback counted `features`, which carries semantic carriers as well as
    holes — so a chamfer proposal could be handed a φ read off the drawing. A real
    number on the wrong feature is worse than no number."""
    ir = eud_to_sketchir_dict(parse_eud(_with_feature("chamfer", "chamfer")))
    carriers = [
        f for f in (ir.get("features") or [])
        if (f.get("feature_type") or f.get("kind")) == "chamfer"
    ]
    assert carriers, "the chamfer proposal must still be carried"
    assert not any(c.get("diameter") for c in carriers), "a chamfer has no diameter to pair"


def test_a_lone_hole_still_takes_the_untargeted_diameter():
    """The other direction: the pairing this fallback exists for must keep working."""
    ir = eud_to_sketchir_dict(parse_eud(_with_feature("hole")))
    holes = [f for f in (ir.get("features") or []) if f.get("kind") == "hole"]
    assert holes and holes[0].get("diameter") == 12


# ── §3.4 — a shaft must never resolve into a flat plate ─────────────────────────

def _rect_shaft():
    """A shaft drawn the ordinary way: a side-view rectangle plus a φ, no polygon."""
    return _payload(
        part_family="shaft",
        geometry={
            "part_family": "shaft",
            "primary_view": "front",
            "entities": [{"id": "body", "kind": "rect", "role": "profile", "confidence": 0.9}],
        },
        dimensions=[
            {"raw": "Ø30", "kind": "diameter", "value": 30, "target": "body", "source": "printed"},
            {"raw": "120", "kind": "linear", "value": 120, "target": "body.l", "source": "printed"},
        ],
    )


def test_rect_profile_shaft_clarifies_instead_of_silently_producing_no_op():
    """`_synthesize_ops` only revolved when a polygon existed and otherwise returned
    op-less and silent — the no-op that let the plate synthesiser downstream claim it."""
    ir = eud_to_sketchir_dict(parse_eud(_rect_shaft()))
    assert not ir.get("ops"), "no revolve profile exists, so no op may be invented"
    assert "shaft_profile" in [c.get("code") for c in ir["clarify"]]


def test_merge_refuses_to_extrude_a_shaft_into_a_plate():
    """ensure_plate_extrude skipped polygons but not shafts, so an op-less shaft plus
    any sheet gauge in the OCR became a plate: a wrong-FAMILY solid whose every
    dimension is real, which is exactly the kind no numeric check catches."""
    from factory_kernel.merge import ensure_plate_extrude

    ir = eud_to_sketchir_dict(parse_eud(_rect_shaft()))
    out = ensure_plate_extrude(ir, ocr_text="SPHC 3.2t")
    assert not out.get("ops"), "a shaft must not acquire a plate extrude"


def test_merge_still_extrudes_a_real_plate():
    """The guard must not disable the synthesiser it is narrowing."""
    from factory_kernel.merge import ensure_plate_extrude

    ir = eud_to_sketchir_dict(parse_eud(_payload()))
    out = ensure_plate_extrude(ir, ocr_text="SPHC 3.2t")
    assert any(o.get("kind") == "extrude" for o in (out.get("ops") or []))


# ── §3.6 — a verdict reached without evidence must not report high confidence ───

def test_photo_verdict_on_empty_ocr_is_not_confident():
    """A .jpg drawing scan classified BEFORE OCR runs has no text, and that was scored
    0.85 — the same as a page we actually read and found to be a photograph."""
    from dispatch import InputKind, classify_input

    r = classify_input(Path("scan.jpg"), ocr_text="", page_count=1)
    assert r.kind == InputKind.PHOTO, "routing is unchanged by this fix"
    assert r.confidence <= 0.5, "a verdict with no evidence must not claim 0.85"
    assert "photo_extension_no_ocr_text" in r.signals


def test_photo_verdict_with_real_photo_evidence_stays_confident():
    """The other direction: text we actually read and judged keeps its confidence."""
    from dispatch import InputKind, classify_input

    r = classify_input(Path("snap.jpg"), ocr_text="photo taken with camera", page_count=1)
    assert r.kind == InputKind.PHOTO
    assert r.confidence >= 0.8
