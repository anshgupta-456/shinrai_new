"""SketchIR — canonical intermediate representation for FACTORY.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, field_validator, model_validator


class Units(str, Enum):
    MM = "mm"
    IN = "in"


class View(str, Enum):
    FRONT = "front"
    TOP = "top"
    SIDE = "side"
    UNKNOWN = "unknown"


Vec2 = Annotated[list[float], Field(min_length=2, max_length=2)]


class RectEntity(BaseModel):
    kind: Literal["rect"] = "rect"
    id: str
    corner: Vec2 = Field(default=[0.0, 0.0])
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class CircleEntity(BaseModel):
    kind: Literal["circle"] = "circle"
    id: str
    center: Vec2
    diameter: float = Field(gt=0)


class PolygonEntity(BaseModel):
    kind: Literal["polygon"] = "polygon"
    id: str
    points: list[Vec2] = Field(min_length=3)


class LineEntity(BaseModel):
    kind: Literal["line"] = "line"
    id: str
    start: Vec2
    end: Vec2


class ArcEntity(BaseModel):
    kind: Literal["arc"] = "arc"
    id: str
    center: Vec2
    radius: float = Field(gt=0)
    start_angle: float
    end_angle: float


Entity = Annotated[
    Union[RectEntity, CircleEntity, PolygonEntity, LineEntity, ArcEntity],
    Field(discriminator="kind"),
]


class LinearDimension(BaseModel):
    type: Literal["linear"] = "linear"
    id: str
    value: float = Field(gt=0)
    target: str  # e.g. "e1.w", "e1.h"


class DiameterDimension(BaseModel):
    type: Literal["diameter"] = "diameter"
    id: str
    value: float = Field(gt=0)
    target: str


class RadiusDimension(BaseModel):
    type: Literal["radius"] = "radius"
    id: str
    value: float = Field(gt=0)
    target: str


Dimension = Annotated[
    Union[LinearDimension, DiameterDimension, RadiusDimension],
    Field(discriminator="type"),
]


class HoleFeature(BaseModel):
    kind: Literal["hole"] = "hole"
    id: str
    center: Vec2
    diameter: float = Field(gt=0)


Feature = Annotated[Union[HoleFeature], Field(discriminator="kind")]


class ExtrudeOp(BaseModel):
    kind: Literal["extrude"] = "extrude"
    profile: str
    height: float = Field(gt=0)


class RevolveOp(BaseModel):
    kind: Literal["revolve"] = "revolve"
    profile: str
    angle: float = Field(default=360.0, gt=0, le=360)


Op = Annotated[Union[ExtrudeOp, RevolveOp], Field(discriminator="kind")]


class ClarifyItem(BaseModel):
    code: str
    message_en: str
    message_ja: str = ""


AnnotationKind = Literal["note", "correction", "qty", "material", "finish", "other"]


class SketchAnnotation(BaseModel):
    """Non-geometry text layer — handwriting, title-block notes, red-pen corrections (P4)."""

    kind: AnnotationKind
    text: str = Field(min_length=1)
    bbox: list[float] | None = None  # [x0, y0, x1, y1] page-normalized optional anchor
    confidence: float | None = Field(default=None, ge=0, le=1)
    supersedes: str | None = None  # dimension id or prior annotation id this overrides


class SketchIR(BaseModel):
    units: Units = Units.MM
    view: View = View.FRONT
    entities: list[Entity] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    features: list[Feature] = Field(default_factory=list)
    ops: list[Op] = Field(default_factory=list)
    annotations: list[SketchAnnotation] = Field(default_factory=list)
    clarify: list[ClarifyItem] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("entities")
    @classmethod
    def unique_entity_ids(cls, entities: list[Entity]) -> list[Entity]:
        seen: set[str] = set()
        for e in entities:
            if e.id in seen:
                raise ValueError(f"duplicate entity id: {e.id}")
            seen.add(e.id)
        return entities

    @model_validator(mode="after")
    def validate_references(self) -> SketchIR:
        ids = {e.id for e in self.entities}
        for op in self.ops:
            if op.profile not in ids:
                raise ValueError(f"{op.kind} profile {op.profile!r} not found in entities")
        for f in self.features:
            if isinstance(f, HoleFeature) and f.diameter <= 0:
                raise ValueError(f"hole {f.id} diameter must be positive")
        return self

    def entity_by_id(self, eid: str) -> Entity | None:
        for e in self.entities:
            if e.id == eid:
                return e
        return None


class ValidationResult(BaseModel):
    ok: bool
    ir: SketchIR | None = None
    errors: list[str] = Field(default_factory=list)
    clarify: list[ClarifyItem] = Field(default_factory=list)


def parse_sketch_ir(data: dict) -> ValidationResult:
    """Parse and validate SketchIR; fail-closed with error list."""
    try:
        ir = SketchIR.model_validate(data)
    except Exception as exc:  # noqa: BLE001 — surface all validation failures
        return ValidationResult(ok=False, errors=[str(exc)])

    clarify = list(ir.clarify)
    if not ir.entities:
        clarify.append(
            ClarifyItem(
                code="no_entities",
                message_en="No geometry entities detected. Add at least one profile shape.",
                message_ja="形状が検出されませんでした。プロファイルを追加してください。",
            )
        )
    for op in ir.ops:
        if isinstance(op, ExtrudeOp) and op.height <= 0:
            clarify.append(
                ClarifyItem(
                    code="extrude_height",
                    message_en=f"Extrude height for {op.profile} must be positive.",
                    message_ja=f"押し出し高さ（{op.profile}）は正の値が必要です。",
                )
            )

    if clarify:
        ir.clarify = clarify
        return ValidationResult(ok=False, ir=ir, clarify=clarify)

    return ValidationResult(ok=True, ir=ir)
