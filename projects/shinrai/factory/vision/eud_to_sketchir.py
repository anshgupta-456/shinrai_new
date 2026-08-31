"""EUD → SketchIR — the trust boundary between AI understanding and deterministic CAD.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The Engineering Understanding Document (``eud.py``) is rich, AI-stage-only. This
module converts it into a STRICT, schema-valid SketchIR so the existing
deterministic pipeline (merge → verify → emit) runs UNCHANGED. Invariants:

  * OCR still owns numbers — we only carry the model's readings; ``merge.py``
    downstream lets explicit OCR labels win. Handwritten numeric changes are NOT
    silently applied over printed dimensions; a pen edit to a measurement becomes
    a review-blocking clarify + a correction annotation, never a rewrite.
  * Vision owns topology only — we build entities/features from the EUD's shape
    proposals and reuse the SAME coercion the sketch path uses
    (``extract_sketch._normalize_vision_ir``).
  * We never emit CAD/coordinates we cannot justify — missing geometry becomes a
    clarify, not a fabricated number.
  * Handwriting, annotations and revisions cross the boundary via the SketchIR
    ``annotations[]`` layer (``SketchAnnotation``); detected views via ``views[]``.

The result is a plain dict ready for ``parse_sketch_ir`` — exactly what the
existing ``factory_pipeline`` already feeds into merge/verify/emit.
"""
from __future__ import annotations

from typing import Any

from eud import EngineeringUnderstandingDocument

# Reuse the sketch path's proven coercion (rect points → w/h, dimension backfill,
# hole placement, duplicate-circle drop, inner-rect → cutout promotion).
from extract_sketch import _normalize_vision_ir

# Per-feature confidence below this routes the feature to review (soft clarify).
LOW_FEATURE_CONF = float(__import__("os").environ.get("FACTORY_EUD_LOW_CONF", "0.55"))

# SketchAnnotation.kind is a fixed literal set — map EUD notes onto it.
_ANNOTATION_KINDS = {"note", "correction", "qty", "material", "finish", "other"}

# Handwritten operation → SketchAnnotation.kind.
_OP_TO_ANNOTATION_KIND = {
    "modify_dimension": "correction",
    "ignore_revision": "correction",
    "remove_feature": "correction",
    "add_feature": "note",
    "mirror": "note",
    "chamfer": "note",
    "fillet": "note",
    "drill": "note",
    "bend": "note",
    "deburr": "note",
    "sequence": "note",
    "finish": "finish",
    "note": "note",
    "unknown": "note",
}

_PROFILE_KINDS = {"rect", "circle", "polygon", "line", "arc"}
_HOLE_KINDS = {"hole"}


def _units(eud: EngineeringUnderstandingDocument) -> str:
    u = (eud.units or "").strip().lower()
    return "in" if u in ("in", "inch", "inches", '"') else "mm"


def _primary_view(eud: EngineeringUnderstandingDocument) -> str:
    pv = (eud.geometry.primary_view or "").strip().lower()
    if pv in ("front", "top", "side"):
        return pv
    for v in eud.views:
        k = (v.kind or "").strip().lower()
        if k in ("front", "top", "side"):
            return k
    return "unknown"


def _thickness_value(eud: EngineeringUnderstandingDocument) -> float | None:
    """Thickness for the extrude height — from a thickness dimension only.

    Never fabricated. ``merge.py`` may still supply/override this from OCR
    downstream; here we use it only to synthesize a deterministic extrude op when
    the reading exists.
    """
    for d in eud.dimensions:
        if (d.kind or "").strip().lower() in ("thickness", "t") and d.value and d.value > 0:
            return float(d.value)
    return None


def _raw_near_sketchir(eud: EngineeringUnderstandingDocument) -> dict[str, Any]:
    """Build the loose, pre-normalization SketchIR-shaped dict from EUD topology."""
    entities: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    for e in eud.geometry.entities:
        d = e.model_dump()
        kind = (d.get("kind") or "").strip().lower()
        role = (d.get("role") or "").strip().lower()
        ftype = (d.get("feature_type") or "").strip().lower()
        conf = d.get("confidence")
        # strip EUD-only fields the SketchIR coercion doesn't expect
        d.pop("role", None)
        d.pop("confidence", None)
        if kind in _HOLE_KINDS or role == "hole":
            d["kind"] = "hole"
            features.append(d)
        elif not ftype and (kind in _PROFILE_KINDS or role in ("profile", "reference", "cutout")):
            entities.append(d)
        elif ftype or kind:
            # CARRY any recognised engineering feature (chamfer/counterbore/slot/…)
            # as a semantic feature instead of dropping it. _normalize_vision_ir
            # routes it to the SketchIR feature carrier; realization is deterministic.
            d["kind"] = "feature"
            d["feature_type"] = ftype or kind
            if conf is not None:
                d["confidence"] = conf
            d.setdefault("source", "vlm")
            d.setdefault("status", "proposed")
            features.append(d)

    dimensions: list[dict[str, Any]] = []
    for i, dim in enumerate(eud.dimensions):
        k = (dim.kind or "").strip().lower()
        if dim.value is None or dim.value <= 0:
            continue
        if k in ("linear", "diameter", "radius", "length", "width", "height", "depth", "dia", "r"):
            dimensions.append({
                "type": k,
                "id": f"d{i + 1}",
                "value": float(dim.value),
                "target": dim.target or "",
            })
        elif k in ("thickness", "t"):
            continue  # consumed by the deterministic extrude synth below (unchanged)
        else:
            # angle/chamfer/pitch/etc. — CARRY as a semantic dimension rather than
            # dropping it; the value survives to review + the manufacturing view.
            dimensions.append({
                "type": "dimension",
                "dim_type": "angular" if k in ("angle", "angular") else (k or "linear"),
                "id": f"d{i + 1}",
                "value": float(dim.value),
                "target": dim.target or "",
            })

    # TRUST-safe hole-diameter propagation. The model READ a number written on the
    # drawing (the EUD tags it source:"printed"/"handwritten") — reading is not
    # fabrication. Without this the diameter lives only in dimensions[] and
    # parse_sketch_ir scrubs the diameter-less hole (the measured hole_count=0%).
    # Authority order is UNCHANGED: OCR still overrides this via merge_sketch_ir.
    def _dia_for(target_id: str) -> float | None:
        for dim in eud.dimensions:
            if (dim.target or "").strip() != target_id:
                continue
            k2 = (dim.kind or "").strip().lower()
            if k2 in ("diameter", "dia", "d") and dim.value and dim.value > 0:
                return float(dim.value)
            if k2 in ("radius", "r") and dim.value and dim.value > 0:
                return float(dim.value) * 2.0
        return None

    _unattached_dia = [
        float(dim.value) * (2.0 if (dim.kind or "").strip().lower() in ("radius", "r") else 1.0)
        for dim in eud.dimensions
        if (dim.kind or "").strip().lower() in ("diameter", "dia", "d", "radius", "r")
        and dim.value and dim.value > 0 and not (dim.target or "").strip()
    ]
    # `features` carries BOTH holes and semantic carriers (chamfer / counterbore /
    # slot proposals, kind="feature"). The lone-φ fallback counted the whole list, so a
    # drawing with one chamfer proposal and one untargeted φ handed the chamfer a
    # diameter — a number read off the drawing attached to the wrong thing, which is
    # worse than not reading it. Only holes take part in the count or the pairing.
    _holes = [f for f in features if (f.get("kind") or "").strip().lower() == "hole"]
    for f in features:
        if f.get("diameter") or f.get("d"):
            continue
        fid = (f.get("id") or "").strip()
        dia = _dia_for(fid) if fid else None
        # Fallback: exactly one HOLE + exactly one untargeted diameter reading → pair them.
        if (
            dia is None
            and (f.get("kind") or "").strip().lower() == "hole"
            and len(_holes) == 1
            and len(_unattached_dia) == 1
        ):
            dia = _unattached_dia[0]
        if dia is not None:
            f["diameter"] = dia

    raw: dict[str, Any] = {
        "units": _units(eud),
        "view": _primary_view(eud),
        "entities": entities,
        "dimensions": dimensions,
        "features": features,
        "relationships": _relationships_from_eud(eud),
        "manufacturing": _manufacturing_from_eud(eud),
        "ops": [],
        "clarify": [],
    }
    return raw


def _relationships_from_eud(eud: EngineeringUnderstandingDocument) -> list[dict[str, Any]]:
    """Carry the EUD's relationships (prose OR structured) into SketchIR relationships[]."""
    out: list[dict[str, Any]] = []
    for i, rel in enumerate(eud.geometry.relationships or []):
        if isinstance(rel, dict):
            out.append({
                "id": str(rel.get("id") or f"rel{i + 1}"),
                "type": str(rel.get("type") or "related"),
                "members": [str(m) for m in (rel.get("members") or [])],
                "note": str(rel.get("note") or ""),
                "confidence": rel.get("confidence"),
                "source": "vlm",
                "status": "proposed",
            })
        elif isinstance(rel, str) and rel.strip():
            out.append({
                "id": f"rel{i + 1}", "type": "note", "members": [],
                "note": rel.strip(), "source": "vlm", "status": "proposed",
            })
    return out


def _manufacturing_from_eud(eud: EngineeringUnderstandingDocument) -> dict[str, Any]:
    """Promote the EUD's title-block/material/notes into the typed manufacturing block."""
    tb = eud.title_block
    return {
        "material": eud.material or (tb.material if tb else None),
        "units": eud.units,
        "part_number": (tb.part_number if tb else None),
        "revision": (tb.revision if tb else None),
        "general_notes": list(eud.manufacturing_notes or []),
    }


def _synthesize_ops(normalized: dict[str, Any], eud: EngineeringUnderstandingDocument) -> None:
    """Add a deterministic extrude/revolve op when the part family + a real
    thickness reading justify it. Never invents a height."""
    ents = [e for e in normalized.get("entities") or [] if isinstance(e, dict)]
    if not ents or normalized.get("ops"):
        return
    family = (eud.part_family or eud.geometry.part_family or "").strip().lower()
    profile = ents[0].get("id") or "plate"

    if "shaft" in family:
        poly = next((e for e in ents if e.get("kind") == "polygon"), None)
        if poly:
            normalized["ops"] = [{"kind": "revolve", "profile": poly.get("id"), "angle": 360}]
            return
        # A shaft is routinely drawn as a side-view RECTANGLE plus a φ list, and this
        # returned op-less for that case. Downstream, ensure_plate_extrude then found a
        # rect with no op and extruded it with whatever sheet gauge the OCR held — a
        # wrong-FAMILY solid presented as a result, which no dimension check catches
        # because every number in it was real. There is no half-profile to revolve
        # without a decision only the operator can make, so say so.
        normalized.setdefault("clarify", []).append({
            "code": "shaft_profile",
            "message_en": (
                "This reads as a shaft but only a rectangular side view was found. "
                "Confirm the revolve profile (or the part family) before CAD."
            ),
            "message_ja": (
                "シャフトと読めますが、矩形の側面図しか見つかりません。"
                "CAD の前に回転プロファイル（または部品ファミリ）を確認してください。"
            ),
        })
        return

    thickness = _thickness_value(eud)
    if thickness is not None:
        normalized["ops"] = [{"kind": "extrude", "profile": profile, "height": thickness}]


def _annotations(eud: EngineeringUnderstandingDocument) -> list[dict[str, Any]]:
    """Handwriting + annotations + revisions → the SketchIR annotation layer."""
    out: list[dict[str, Any]] = []

    for note in eud.handwritten_notes:
        if not (note.raw or "").strip():
            continue
        kind = _OP_TO_ANNOTATION_KIND.get((note.operation or "").strip().lower(), "note")
        out.append({
            "kind": kind,
            "text": note.raw.strip(),
            "confidence": note.confidence or None,
            "supersedes": note.target if kind == "correction" else None,
        })

    for a in eud.annotations:
        if not (a.raw or "").strip():
            continue
        kind = (a.kind or "note").strip().lower()
        if kind not in _ANNOTATION_KINDS:
            kind = "note" if kind not in ("material", "finish", "qty") else kind
        out.append({
            "kind": kind if kind in _ANNOTATION_KINDS else "other",
            "text": a.raw.strip(),
            "confidence": a.confidence or None,
            "supersedes": a.target,
        })

    for r in eud.revision_notes:
        text = (r.raw or r.change or "").strip()
        if not text:
            continue
        out.append({
            "kind": "correction",
            "text": text if not r.revision else f"[{r.revision}] {text}",
            "confidence": r.confidence or None,
            "supersedes": r.supersedes,
        })
    return out


def _views(eud: EngineeringUnderstandingDocument) -> list[dict[str, Any]]:
    views: list[dict[str, Any]] = []
    for i, v in enumerate(eud.views):
        kind = (v.kind or "unknown").strip().lower()
        if kind not in ("front", "top", "side", "unknown"):
            kind = "unknown"  # SourceView.kind is the View enum
        views.append({
            "id": f"view-{v.page}-{i + 1}",
            "kind": kind,
            "page": max(1, int(v.page or 1)),
            "entity_ids": [],
        })
    return views


def _clarify(eud: EngineeringUnderstandingDocument, normalized: dict[str, Any]) -> list[dict[str, Any]]:
    """Ambiguities + low per-feature confidence + handwritten dimension conflicts."""
    clarify: list[dict[str, Any]] = list(normalized.get("clarify") or [])
    seen = {c.get("code") for c in clarify if isinstance(c, dict)}

    def add(code: str, en: str, ja: str) -> None:
        if code not in seen:
            clarify.append({"code": code, "message_en": en, "message_ja": ja})
            seen.add(code)

    for amb in eud.ambiguities:
        add(amb.code or "ambiguous_region", amb.message_en or "Ambiguous region needs review.",
            amb.message_ja or "曖昧な領域の確認が必要です。")

    for fc in eud.feature_confidence:
        # `if fc.confidence and ...` skipped 0.0, because 0.0 is falsy — the one reading
        # the model flagged as worthless was the one that never asked for review. Unknown
        # (None) is the same answer: we cannot say it was read, so it is reviewed.
        if fc.confidence is None or fc.confidence < LOW_FEATURE_CONF:
            shown = "unknown" if fc.confidence is None else f"{fc.confidence:.2f}"
            add(
                f"low_confidence_{(fc.feature or 'feature').strip().lower().replace(' ', '_')}_note",
                f"Low confidence reading feature '{fc.feature}' ({shown}) — please review.",
                f"特徴『{fc.feature}』の読み取り信頼度が低い（{shown}）ため確認してください。",
            )

    # A handwritten measurement change conflicts with the printed drawing → STOP
    # for review (hard). We do NOT apply it over OCR; the operator resolves it.
    for note in eud.handwritten_notes:
        if (note.operation or "").strip().lower() == "modify_dimension":
            add(
                "dimension_conflict",
                f"Handwritten change '{note.raw}' alters a printed dimension — confirm which value is correct.",
                f"手書きの変更『{note.raw}』が印刷寸法を変更しています。正しい値を確認してください。",
            )
    return clarify


def factory_eud_constraints_enabled() -> bool:
    """Phase 3 gate: route EUD → constraint graph → SketchIR (default OFF)."""
    return __import__("os").environ.get("FACTORY_EUD_CONSTRAINTS", "0") == "1"


_EUD_KIND_TO_OCR = {
    "diameter": "diameter", "dia": "diameter", "radius": "radius", "r": "radius",
    "thickness": "thickness", "t": "thickness", "linear": "linear", "length": "linear",
    "width": "linear", "height": "linear", "depth": "linear",
}


def _eud_ocr_blob(eud: EngineeringUnderstandingDocument) -> str:
    """Synthesize OCR-like text from the EUD's dimension readings + relationships so the
    constraint graph (which parses text) sees the model's understanding even when the raw
    OCR is sparse. This carries the model's READINGS, not fabricated numbers."""
    parts: list[str] = []
    for d in eud.dimensions:
        if d.value is None or d.value <= 0:
            continue
        k = (d.kind or "").strip().lower()
        if k in ("diameter", "dia"):
            parts.append(f"φ{d.value:g}")
        elif k in ("radius", "r"):
            parts.append(f"R{d.value:g}")
        elif k in ("thickness", "t"):
            parts.append(f"t={d.value:g}")
        else:
            parts.append(f"{d.value:g}mm")
    for rel in eud.geometry.relationships or []:
        parts.append(str(rel))
    return " ".join(parts)


def eud_to_sketchir_via_constraints(
    eud: EngineeringUnderstandingDocument, ocr_text: str = ""
) -> dict[str, Any] | None:
    """Phase 3: EUD → Constraint Graph → SketchIR. Route the model's understanding through
    the deterministic constraint solver (hole-pattern / plate-dim / thickness reasoning)
    rather than the direct converter — *software reasons* over the understanding. Returns
    None when the solver can't build an IR (caller falls back to the direct path). TRUST
    unchanged: numbers come from OCR / the model's readings, never fabricated."""
    from factory_kernel.constraint_graph import build_constraint_graph
    from factory_kernel.ir_from_constraints import ir_from_constraints
    from factory_kernel.merge import OcrDimension

    blob = ((ocr_text or "").strip() + "\n" + _eud_ocr_blob(eud)).strip()
    ocr_dims: list[Any] = []
    for d in eud.dimensions:
        k = _EUD_KIND_TO_OCR.get((d.kind or "").strip().lower())
        if k and d.value and d.value > 0:
            ocr_dims.append(OcrDimension(kind=k, value=float(d.value), unit=None,
                                         source=(d.source or "printed")))
    family = (eud.part_family or eud.geometry.part_family or "unknown").strip().lower()
    try:
        graph = build_constraint_graph(blob, part_family=family, parsed_dimensions=ocr_dims or None)
        ir_dict, _conf = ir_from_constraints(graph, blob)
    except Exception:  # noqa: BLE001 — fall back to the direct converter
        return None
    if not isinstance(ir_dict, dict) or not ir_dict.get("entities"):
        return None
    # Overlay the EUD's intent layer (handwriting/annotations/revisions + views + clarify).
    ir_dict["annotations"] = _annotations(eud)
    ir_dict["views"] = _views(eud)
    ir_dict["clarify"] = _clarify(eud, ir_dict)
    return ir_dict


def _preserve_uncertain_features(normalized: dict[str, Any]) -> dict[str, Any]:
    """P1.3: a feature we cannot fully realize (a hole with no readable diameter) must
    surface as needs_review — a PER-FEATURE clarify + a metadata record — not vanish
    silently when parse_sketch_ir scrubs it. TRUST-safe: we still do not emit a hole
    without a diameter (never fabricated); we just keep it VISIBLE for the operator."""
    uncertain: list[dict[str, Any]] = []
    for f in normalized.get("features") or []:
        if not isinstance(f, dict):
            continue
        if (f.get("kind") or "").lower() == "hole" and not (f.get("diameter") or f.get("d")):
            uncertain.append({"id": f.get("id") or "hole", "kind": "hole",
                              "status": "needs_review", "reason": "no_readable_diameter"})
    if not uncertain:
        return normalized
    clarify = list(normalized.get("clarify") or [])
    seen = {c.get("code") for c in clarify if isinstance(c, dict)}
    for u in uncertain:
        code = f"hole_diameter_{u['id']}"
        if code not in seen:
            clarify.append({
                "code": code,
                "message_en": f"Hole '{u['id']}' has no readable diameter — enter it to include this hole.",
                "message_ja": f"穴『{u['id']}』の径が読み取れません — この穴を含めるには入力してください。",
            })
            seen.add(code)
    normalized["clarify"] = clarify
    meta = normalized.get("metadata") if isinstance(normalized.get("metadata"), dict) else {}
    meta["eud_uncertain_features"] = uncertain
    normalized["metadata"] = meta
    return normalized


def eud_to_sketchir_dict(eud: EngineeringUnderstandingDocument, ocr_text: str = "") -> dict[str, Any]:
    """Convert an EUD into a plain SketchIR-shaped dict (ready for parse_sketch_ir).

    The output is deliberately fed through the SAME merge/verify/emit path the
    existing vision result uses — this function only crosses the boundary; it does
    not judge readiness (verify.py remains the authority).
    """
    used_constraints = False
    normalized: dict[str, Any] | None = None
    if factory_eud_constraints_enabled():
        normalized = eud_to_sketchir_via_constraints(eud, ocr_text)
        used_constraints = normalized is not None

    if normalized is None:
        raw = _raw_near_sketchir(eud)
        normalized = _normalize_vision_ir(raw)
        if not isinstance(normalized, dict):
            normalized = raw
        _synthesize_ops(normalized, eud)
        normalized["annotations"] = _annotations(eud)
        normalized["views"] = _views(eud)
        normalized["clarify"] = _clarify(eud, normalized)

    _preserve_uncertain_features(normalized)

    meta = normalized.get("metadata")
    if not isinstance(meta, dict):
        meta = {}
    meta.update({
        "source_stage": "eud_constraints" if used_constraints else "eud",
        "eud_document_type": eud.document_type,
        "eud_confidence": eud.confidence,
        "eud_min_feature_confidence": eud.min_feature_confidence(),
        "eud_feature_confidence": {fc.feature: fc.confidence for fc in eud.feature_confidence},
        "eud_part_family": eud.part_family or eud.geometry.part_family,
        "eud_material": eud.material or (eud.title_block.material if eud.title_block else None),
        "eud_sources_used": eud.sources_used,
        "eud_manufacturing_notes": list(eud.manufacturing_notes or []),
    })
    normalized["metadata"] = meta
    return normalized
