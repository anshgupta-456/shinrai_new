"""Resolve SketchIR dimensions onto concrete geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from factory_kernel.ir import (
    CircleEntity,
    ExtrudeOp,
    HoleFeature,
    REALIZED_FEATURE_TYPES,
    RectCutoutFeature,
    RectEntity,
    SemanticFeature,
    SketchIR,
    PolygonEntity,
)
from factory_kernel.merge import harvest_sheet_thickness, sanitize_plate_extrude


@dataclass
class ResolvedRect:
    id: str
    x: float
    y: float
    width: float
    height: float


@dataclass
class ResolvedCircle:
    id: str
    cx: float
    cy: float
    diameter: float


@dataclass
class ResolvedPolygon:
    id: str
    points: list[tuple[float, float]]


@dataclass
class ResolvedHole:
    id: str
    cx: float
    cy: float
    diameter: float


@dataclass
class ResolvedRectCutout:
    id: str
    x: float
    y: float
    width: float
    height: float


@dataclass
class ResolvedSemanticFeature:
    """A carried engineering feature. ``realized`` = the emitter can build it as
    geometry (counterbore/countersink/slot/obround/pocket with the needed params
    at a known position); otherwise it is preserved for HITL review + the
    manufacturing view but never silently dropped and never fabricated as a solid."""

    id: str
    feature_type: str
    cx: float
    cy: float
    params: dict
    realized: bool


def _is_num(v: Any) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def _semantic_feature_realized(ftype: str, params: dict, has_center: bool) -> bool:
    """Mirror of the emitters' capability — keep in sync with emit_cadquery /
    emit_openscad + verify._feature_realized. Requires a position and the
    feature-specific NUMERIC parameters read from the drawing (never fabricated)."""
    if ftype not in REALIZED_FEATURE_TYPES or not has_center:
        return False
    required = {
        "counterbore": ("thru_dia", "cbore_dia", "cbore_depth"),
        "countersink": ("thru_dia", "csk_dia"),
        "slot": ("length", "width"),
        "obround": ("length", "width"),
        "pocket": ("width", "height", "depth"),
    }.get(ftype)
    if not required:
        return False
    return all(_is_num(params.get(k)) for k in required)


DEFAULT_PREVIEW_HEIGHT_MM = 6.0
DEFAULT_PREVIEW_HEIGHT_IN = 0.24
PREVIEW_HEIGHT_RATIO = 0.18
MIN_PREVIEW_HEIGHT_MM = 3.0
MAX_PREVIEW_HEIGHT_MM = 12.0
MIN_PREVIEW_HEIGHT_IN = 0.125
MAX_PREVIEW_HEIGHT_IN = 0.5


@dataclass
class ResolvedModel:
    units: str
    rects: list[ResolvedRect] = field(default_factory=list)
    circles: list[ResolvedCircle] = field(default_factory=list)
    polygons: list[ResolvedPolygon] = field(default_factory=list)
    holes: list[ResolvedHole] = field(default_factory=list)
    cutouts: list[ResolvedRectCutout] = field(default_factory=list)
    semantic_features: list[ResolvedSemanticFeature] = field(default_factory=list)
    extrude_profile: str | None = None
    extrude_height: float | None = None
    revolve_profile: str | None = None
    revolve_angle: float | None = None
    preview_solidified: bool = False


def _primary_profile_id(ir: SketchIR) -> str | None:
    """Pick the main 2D profile entity for preview extrude."""
    for kind in ("rect", "polygon", "circle"):
        for ent in ir.entities:
            if ent.kind == kind:
                return ent.id
    return None


def _profile_span(ir: SketchIR, profile_id: str | None) -> float | None:
    """Return the smaller XY span of the primary profile, for visible 3D previews."""
    if not profile_id:
        return None
    ent = ir.entity_by_id(profile_id)
    if ent is None:
        return None
    if isinstance(ent, RectEntity):
        return min(float(ent.width), float(ent.height))
    if isinstance(ent, CircleEntity):
        return float(ent.diameter)
    if isinstance(ent, PolygonEntity):
        xs = [float(p[0]) for p in ent.points]
        ys = [float(p[1]) for p in ent.points]
        if not xs or not ys:
            return None
        return min(max(xs) - min(xs), max(ys) - min(ys))
    return None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _infer_preview_extrude_height(ir: SketchIR, profile_id: str | None = None) -> float:
    """Default slab thickness so 2D sketches still render as 3D solids."""
    meta = ir.metadata or {}
    for key in ("preview_extrude_height", "thickness", "extrude_height"):
        raw = meta.get(key)
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value

    for dim in ir.dimensions:
        target = dim.target.lower()
        if target in {"thickness", "t", "depth", "extrude", "height"} or target.endswith(".t"):
            if dim.type == "linear" and dim.value > 0:
                return float(dim.value)

    units = ir.units.value if hasattr(ir.units, "value") else str(ir.units)
    span = _profile_span(ir, profile_id)
    if span is not None and span > 0:
        if units == "in":
            return round(_clamp(span * PREVIEW_HEIGHT_RATIO, MIN_PREVIEW_HEIGHT_IN, MAX_PREVIEW_HEIGHT_IN), 3)
        return round(_clamp(span * PREVIEW_HEIGHT_RATIO, MIN_PREVIEW_HEIGHT_MM, MAX_PREVIEW_HEIGHT_MM), 3)
    return DEFAULT_PREVIEW_HEIGHT_IN if units == "in" else DEFAULT_PREVIEW_HEIGHT_MM


def _apply_preview_solid(model: ResolvedModel, ir: SketchIR) -> None:
    """2D-only sketches get a thin linear_extrude so OpenSCAD preview is 3D."""
    if model.extrude_profile or model.revolve_profile:
        return
    profile_id = _primary_profile_id(ir)
    if not profile_id:
        return
    model.extrude_profile = profile_id
    model.extrude_height = _infer_preview_extrude_height(ir, profile_id)
    model.preview_solidified = True


def _apply_dimensions(ir: SketchIR) -> None:
    """Apply dimension overrides to entities (mutates copy via rebuild — caller passes fresh IR).

    When multiple dims target the same property (e.g. labeled ``w=360`` and
    ``ocr_w=80``), prefer the larger credible plate edge and never let a later
    OCR underfit silently overwrite a better labeled size.
    """
    entity_map = {e.id: e for e in ir.entities}
    # Collect candidates per (entity_id, prop) then pick best.
    rect_w: dict[str, list[tuple[float, str]]] = {}
    rect_h: dict[str, list[tuple[float, str]]] = {}
    circle_d: dict[str, list[tuple[float, str]]] = {}
    for dim in ir.dimensions:
        target = dim.target
        dim_id = str(getattr(dim, "id", "") or "")
        dim_type = str(getattr(dim, "type", "") or "")
        if "." in target:
            eid, prop = target.split(".", 1)
            ent = entity_map.get(eid)
            if ent is None or not isinstance(ent, RectEntity):
                continue
            if prop == "w":
                rect_w.setdefault(eid, []).append((float(dim.value), dim_id))
            elif prop == "h":
                rect_h.setdefault(eid, []).append((float(dim.value), dim_id))
        else:
            ent = entity_map.get(target)
            if ent is None:
                for f in ir.features:
                    if f.id == target and isinstance(f, HoleFeature):
                        # Prefer plausible hole diameters (≤50) over spacing misreads (e.g. 114).
                        val = float(dim.value)
                        if 0.8 <= val <= 50.0 or f.diameter <= 0:
                            f.diameter = val
                continue
            if isinstance(ent, CircleEntity) and dim_type in ("diameter", "linear", "radius"):
                val = float(dim.value)
                if dim_type == "radius":
                    val = val * 2.0
                circle_d.setdefault(target, []).append((val, dim_id))

    def _pick_edge(cands: list[tuple[float, str]], current: float) -> float:
        if not cands:
            return current
        # Prefer non-ocr_ ids; among those, largest ≥10mm; else largest overall.
        labeled = [v for v, i in cands if not i.startswith("ocr_")]
        ocr_only = [v for v, i in cands if i.startswith("ocr_")]
        # When a labeled dim agrees with the entity (±20%), keep it — do not let a
        # larger noisy ocr_* sibling (common on multi-view sheets) overwrite.
        if labeled and current > 0:
            close = [v for v in labeled if abs(v - current) / current < 0.2]
            if close:
                return max(close)
        pool = labeled or ocr_only
        best = max(pool)
        # If current entity is tiny vs a labeled dim, take labeled.
        if labeled and (current <= 0 or best >= current * 1.5 or current < 10):
            return best
        if best > 0 and (not labeled or best >= current * 0.9):
            return best
        return current

    for eid, cands in rect_w.items():
        ent = entity_map.get(eid)
        if isinstance(ent, RectEntity):
            ent.width = _pick_edge(cands, float(ent.width))
    for eid, cands in rect_h.items():
        ent = entity_map.get(eid)
        if isinstance(ent, RectEntity):
            ent.height = _pick_edge(cands, float(ent.height))
    for eid, cands in circle_d.items():
        ent = entity_map.get(eid)
        if isinstance(ent, CircleEntity):
            ent.diameter = _pick_edge(cands, float(ent.diameter))


def _thickness_dim_values(ir: SketchIR) -> list[float]:
    vals: list[float] = []
    for dim in ir.dimensions:
        target = str(getattr(dim, "target", "") or "").lower()
        dim_type = str(getattr(dim, "type", "") or "")
        dim_id = str(getattr(dim, "id", "") or "").lower()
        semantic = str(getattr(dim, "dim_type", "") or "").lower()
        is_thickness = (
            "thickness" in target
            or target in ("t", "depth", "extrude", "height")
            or target.endswith(".t")
            or dim_id in ("t", "t1", "t2")
            or "thick" in dim_id
            or dim_type == "thickness"
            or semantic == "thickness"
        )
        if not is_thickness:
            continue
        val = float(dim.value)
        if 0.1 <= val <= 50.0:
            vals.append(val)
    return vals


def _apply_thickness_to_extrude(ir: SketchIR) -> None:
    """Bind plate_thickness / t labels onto extrude height when credible."""
    vals = _thickness_dim_values(ir)
    if not vals:
        return
    # Prefer the largest sheet-gauge candidate; conflicting OCR pairs (0.25 vs 0.5)
    # should not leave the solid on an unrelated preview height.
    best = max(vals)
    for i, op in enumerate(ir.ops):
        if isinstance(op, ExtrudeOp):
            ir.ops[i] = ExtrudeOp(kind="extrude", profile=op.profile, height=best)


def materialize_dimensions(data: dict[str, Any]) -> dict[str, Any]:
    """Write labeled dimension overrides back into entity/feature/op fields.

    ``resolve()`` applies dims only in-memory for emit. The stored job IR often
    still carries underfit sizes (e.g. outer_circle Ø2 while d1=100), so Review
    forms and holes_off_plate gates see the wrong numbers. Call this before
    persisting IR after extract / operator PATCH.
    """
    if not isinstance(data, dict):
        return data
    try:
        from factory_kernel.ir import SketchIR as SketchIRModel

        blob = dict(data)
        ocr_blob = ""
        meta = blob.get("metadata") if isinstance(blob.get("metadata"), dict) else {}
        if isinstance(meta, dict):
            ocr_blob = str(meta.get("ocr_text") or "")
        sanitize_plate_extrude(blob, ocr_text=ocr_blob)
        working = SketchIRModel.model_validate(blob)
        _apply_dimensions(working)
        _apply_thickness_to_extrude(working)
        out = working.model_dump()
        # Preserve metadata keys the pydantic dump may reshape, then re-attach
        # operator/provenance fields from the input.
        if isinstance(meta, dict):
            merged_meta = dict(out.get("metadata") or {})
            for key, val in meta.items():
                if key not in merged_meta or merged_meta.get(key) in (None, {}, []):
                    merged_meta[key] = val
            out["metadata"] = merged_meta
        return out
    except Exception:  # noqa: BLE001 — fail-soft; never block the pipeline
        return data


def resolve(ir: SketchIR) -> ResolvedModel:
    """Build a resolved numeric model from validated SketchIR."""
    # Work on a copy so dimension application does not mutate caller state
    data = ir.model_dump()
    # Clamp flat-plate extrude that equals outline W/H (Height:340 → cube bug).
    ocr_blob = ""
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    if isinstance(meta, dict):
        ocr_blob = str(meta.get("ocr_text") or "")
    sanitize_plate_extrude(data, ocr_text=ocr_blob)
    from factory_kernel.ir import SketchIR as SketchIRModel

    working = SketchIRModel.model_validate(data)
    _apply_dimensions(working)

    model = ResolvedModel(units=working.units.value)

    for ent in working.entities:
        if isinstance(ent, RectEntity):
            model.rects.append(
                ResolvedRect(
                    id=ent.id,
                    x=float(ent.corner[0]),
                    y=float(ent.corner[1]),
                    width=float(ent.width),
                    height=float(ent.height),
                )
            )
        elif isinstance(ent, CircleEntity):
            model.circles.append(
                ResolvedCircle(
                    id=ent.id,
                    cx=float(ent.center[0]),
                    cy=float(ent.center[1]),
                    diameter=float(ent.diameter),
                )
            )
        elif isinstance(ent, PolygonEntity):
            model.polygons.append(
                ResolvedPolygon(
                    id=ent.id,
                    points=[(float(p[0]), float(p[1])) for p in ent.points],
                )
            )

    for feat in working.features:
        if isinstance(feat, HoleFeature):
            model.holes.append(
                ResolvedHole(
                    id=feat.id,
                    cx=float(feat.center[0]),
                    cy=float(feat.center[1]),
                    diameter=float(feat.diameter),
                )
            )
        elif isinstance(feat, RectCutoutFeature):
            model.cutouts.append(
                ResolvedRectCutout(
                    id=feat.id,
                    x=float(feat.corner[0]),
                    y=float(feat.corner[1]),
                    width=float(feat.width),
                    height=float(feat.height),
                )
            )
        elif isinstance(feat, SemanticFeature):
            ftype = (feat.feature_type or "").strip().lower()
            params = dict(feat.params or {})
            has_center = isinstance(feat.center, list) and len(feat.center) >= 2
            if has_center:
                cx, cy = float(feat.center[0]), float(feat.center[1])
            elif model.rects:
                r0 = model.rects[0]
                cx, cy = r0.x + r0.width / 2, r0.y + r0.height / 2
            else:
                cx, cy = 0.0, 0.0
            model.semantic_features.append(
                ResolvedSemanticFeature(
                    id=feat.id,
                    feature_type=ftype,
                    cx=cx,
                    cy=cy,
                    params=params,
                    # realization needs a position from the drawing, not the plate-
                    # center fallback — a fallback-placed feature stays carried-only.
                    realized=_semantic_feature_realized(ftype, params, has_center),
                )
            )

    for op in working.ops:
        if op.kind == "extrude":
            model.extrude_profile = op.profile
            model.extrude_height = float(op.height)
        elif op.kind == "revolve":
            model.revolve_profile = op.profile
            model.revolve_angle = float(op.angle)

    _normalize_l_profile_extrude_depth(model, working)
    # Final guard: if still absurd vs plate outline, clamp from OCR gauge.
    _normalize_plate_extrude_vs_outline(model, working, ocr_blob)
    _apply_preview_solid(model, working)
    return model


def _normalize_plate_extrude_vs_outline(
    model: ResolvedModel, ir: SketchIR, ocr_text: str = ""
) -> None:
    """If flat-plate extrude ≈ plate W or H, rewrite to sheet gauge."""
    if model.polygons or model.revolve_profile:
        return
    if any(getattr(op, "kind", None) == "sheet_bend" for op in ir.ops):
        return
    if not model.rects or model.extrude_height is None:
        return
    h = float(model.extrude_height)
    outline_hit = False
    for r in model.rects:
        for edge in (float(r.width), float(r.height)):
            if edge > 0 and abs(h - edge) / max(edge, 1e-6) < 0.08:
                outline_hit = True
                break
        if outline_hit:
            break
    if not outline_hit and h <= 50.0:
        return
    gauge = harvest_sheet_thickness(ocr_text)
    if gauge is None:
        meta = ir.metadata or {}
        raw = meta.get("sheet_thickness_mm") or meta.get("thickness")
        try:
            if raw is not None:
                gauge = float(raw)
        except (TypeError, ValueError):
            gauge = None
    if gauge is not None and gauge > 0:
        model.extrude_height = gauge
    elif outline_hit:
        model.extrude_height = 3.0


def _l_wall_thickness_from_polygon(poly: ResolvedPolygon) -> float | None:
    """Infer sheet thickness from an L-profile polygon (min edge length of the wall)."""
    if len(poly.points) < 4:
        return None
    edges: list[float] = []
    pts = poly.points
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        edges.append(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
    positive = [e for e in edges if e > 0.05]
    if not positive:
        return None
    return min(positive)


def _normalize_l_profile_extrude_depth(model: ResolvedModel, ir: SketchIR) -> None:
    """L-profiles must extrude by bracket WIDTH, not sheet thickness.

    Older IRs set extrude height = t (e.g. 1.6mm) which renders as a paper-thin
    wireframe. When a sheet_bend op is present and extrude ≈ wall thickness,
    rewrite to a visible depth.
    """
    has_bend = any(getattr(op, "kind", None) == "sheet_bend" for op in ir.ops)
    if not has_bend or not model.extrude_profile or model.extrude_height is None:
        return
    poly = next((p for p in model.polygons if p.id == model.extrude_profile), None)
    if poly is None and model.polygons:
        poly = model.polygons[0]
    if poly is None:
        return
    wall = _l_wall_thickness_from_polygon(poly)
    if wall is None:
        return
    h = float(model.extrude_height)
    # Thin = extrude within ~2× wall thickness (classic bug: height=t).
    if h > wall * 2.5:
        return
    # Prefer explicit width dim if present.
    for dim in ir.dimensions:
        target = str(getattr(dim, "target", "") or "").lower()
        dim_id = str(getattr(dim, "id", "") or "").lower()
        if dim_id in {"width", "extrude", "length", "depth"} or target.endswith(".extrude"):
            try:
                val = float(dim.value)
            except (TypeError, ValueError):
                continue
            if val > wall * 3:
                model.extrude_height = val
                return
    xs = [p[0] for p in poly.points]
    ys = [p[1] for p in poly.points]
    leg_short = min(max(xs) - min(xs), max(ys) - min(ys))
    model.extrude_height = max(leg_short * 0.35, wall * 20.0, 25.0)
