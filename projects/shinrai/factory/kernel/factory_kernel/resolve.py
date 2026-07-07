"""Resolve SketchIR dimensions onto concrete geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.ir import (
    CircleEntity,
    HoleFeature,
    RectCutoutFeature,
    RectEntity,
    SketchIR,
    PolygonEntity,
)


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
    """Apply dimension overrides to entities (mutates copy via rebuild — caller passes fresh IR)."""
    entity_map = {e.id: e for e in ir.entities}
    for dim in ir.dimensions:
        target = dim.target
        if "." in target:
            eid, prop = target.split(".", 1)
            ent = entity_map.get(eid)
            if ent is None:
                continue
            if isinstance(ent, RectEntity) and prop == "w":
                ent.width = dim.value
            elif isinstance(ent, RectEntity) and prop == "h":
                ent.height = dim.value
        else:
            ent = entity_map.get(target)
            if ent is None:
                for f in ir.features:
                    if f.id == target and isinstance(f, HoleFeature):
                        f.diameter = dim.value
                continue
            if isinstance(ent, CircleEntity) and dim.type in ("diameter", "linear"):
                ent.diameter = dim.value


def resolve(ir: SketchIR) -> ResolvedModel:
    """Build a resolved numeric model from validated SketchIR."""
    # Work on a copy so dimension application does not mutate caller state
    data = ir.model_dump()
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

    for op in working.ops:
        if op.kind == "extrude":
            model.extrude_profile = op.profile
            model.extrude_height = float(op.height)
        elif op.kind == "revolve":
            model.revolve_profile = op.profile
            model.revolve_angle = float(op.angle)

    _apply_preview_solid(model, working)
    return model
