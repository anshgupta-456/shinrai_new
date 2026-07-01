"""Resolve SketchIR dimensions onto concrete geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.ir import (
    CircleEntity,
    HoleFeature,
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
class ResolvedModel:
    units: str
    rects: list[ResolvedRect] = field(default_factory=list)
    circles: list[ResolvedCircle] = field(default_factory=list)
    polygons: list[ResolvedPolygon] = field(default_factory=list)
    holes: list[ResolvedHole] = field(default_factory=list)
    extrude_profile: str | None = None
    extrude_height: float | None = None
    revolve_profile: str | None = None
    revolve_angle: float | None = None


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

    for op in working.ops:
        if op.kind == "extrude":
            model.extrude_profile = op.profile
            model.extrude_height = float(op.height)
        elif op.kind == "revolve":
            model.revolve_profile = op.profile
            model.revolve_angle = float(op.angle)

    return model
