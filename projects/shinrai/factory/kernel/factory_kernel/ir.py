"""SketchIR — canonical intermediate representation for FACTORY.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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


# Engineering dimension semantics beyond the core three. The deterministic
# resolver consumes linear/diameter/radius; SemanticDimension carries the rest
# (angular, thickness, depth, offset, center_distance, pitch, bolt-circle Ø …)
# so the semantics survive to HITL + the manufacturing view instead of being
# dropped or silently reclassified as a generic linear number.
SEMANTIC_DIMENSION_TYPES = (
    "angular",
    "thickness",
    "depth",
    "offset",
    "center_distance",
    "pitch",
    "bolt_circle_diameter",
    "chamfer",
)


class SemanticDimension(BaseModel):
    """Open dimension carrier. ``dim_type`` names the semantic kind; ``value`` is
    the read number (never fabricated). Carried through the pipeline for review
    and manufacturing context; unresolved by the geometry emitter by design."""

    model_config = ConfigDict(extra="allow")
    type: Literal["dimension"] = "dimension"
    id: str
    dim_type: str
    value: float
    target: str = ""
    unit: str | None = None
    bbox: list[float] | None = None  # [x0,y0,x1,y1] page-normalized anchor
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: str | None = None        # ocr | vlm | cv | merge | operator
    status: str = "proposed"         # proposed | verified | modified | rejected | added
    linked_ocr: list[str] = Field(default_factory=list)


Dimension = Annotated[
    Union[LinearDimension, DiameterDimension, RadiusDimension, SemanticDimension],
    Field(discriminator="type"),
]


class HoleFeature(BaseModel):
    kind: Literal["hole"] = "hole"
    id: str
    center: Vec2
    diameter: float = Field(gt=0)


class RectCutoutFeature(BaseModel):
    """Rectangular through-cut (window/slot) subtracted from the plate profile."""

    kind: Literal["rect_cutout"] = "rect_cutout"
    id: str
    corner: Vec2 = Field(default=[0.0, 0.0])
    width: float = Field(gt=0)
    height: float = Field(gt=0)


# The full manufacturing-feature vocabulary the extractor may recognise. The
# deterministic kernel REALIZES the tractable subset (REALIZED_FEATURE_TYPES) into
# solid geometry; every other detected feature is CARRIED as a SemanticFeature
# (status=proposed) for HITL review and never silently discarded. Carrying a
# reading is not fabricating geometry — TRUST-safe.
SEMANTIC_FEATURE_TYPES = (
    "chamfer",
    "fillet",
    "counterbore",
    "countersink",
    "slot",
    "obround",
    "keyway",
    "pocket",
    "boss",
    "groove",
    "rib",
    "taper",
    "thread",
    "spotface",
    "bolt_circle",
    "pattern",
    "hole_array",
    "extrusion",
    "revolved_feature",
    "bend",
    "blind_hole",
    "through_hole",
    "tapped_hole",
)

# Semantic features the emitters can currently turn into real geometry as
# deterministic cuts at a known position. Edge cosmetics (chamfer/fillet) and
# annotation-like features (thread/bolt_circle/pattern) are CARRIED for review
# rather than guessed — verify.py surfaces them and, for structural ones with
# missing parameters, blocks quote-readiness until an operator resolves them.
REALIZED_FEATURE_TYPES = (
    "counterbore",
    "countersink",
    "slot",
    "obround",
    "pocket",
)

# Structural features whose absence from the solid is a real geometry gap (not a
# cosmetic edge detail). If detected but not realized, quote-readiness is blocked.
STRUCTURAL_FEATURE_TYPES = (
    "counterbore",
    "countersink",
    "slot",
    "obround",
    "pocket",
    "keyway",
)


class SemanticFeature(BaseModel):
    """Open engineering-feature carrier for the full manufacturing vocabulary.

    ``feature_type`` names the semantic feature (chamfer, counterbore, slot,
    thread, bolt_circle, …). ``params`` holds feature-specific values read from
    the drawing (e.g. cbore diameter/depth, chamfer distance/angle, thread spec).
    HITL fields (confidence/source/status/bbox/linked_*) travel with the feature
    so the review envelope and manufacturing view are populated directly.
    """

    model_config = ConfigDict(extra="allow")
    kind: Literal["feature"] = "feature"
    id: str
    feature_type: str
    center: Vec2 | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    bbox: list[float] | None = None  # [x0,y0,x1,y1] page-normalized anchor
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: str | None = None        # ocr | vlm | cv | merge | operator
    status: str = "proposed"         # proposed | verified | modified | rejected | added
    linked_dimensions: list[str] = Field(default_factory=list)
    linked_ocr: list[str] = Field(default_factory=list)

    def realizable(self) -> bool:
        """True when the deterministic emitter can build this feature as geometry."""
        return (self.feature_type or "").strip().lower() in REALIZED_FEATURE_TYPES


Feature = Annotated[
    Union[HoleFeature, RectCutoutFeature, SemanticFeature],
    Field(discriminator="kind"),
]


class ExtrudeOp(BaseModel):
    kind: Literal["extrude"] = "extrude"
    profile: str
    height: float = Field(gt=0)


class RevolveOp(BaseModel):
    kind: Literal["revolve"] = "revolve"
    profile: str
    angle: float = Field(default=360.0, gt=0, le=360)


class SheetBendOp(BaseModel):
    """One formed sheet-metal bend with evidence-backed dimensions."""

    kind: Literal["sheet_bend"] = "sheet_bend"
    profile: str
    angle_deg: float = Field(default=90.0, gt=0, le=180)
    radius: float = Field(default=1.0, gt=0)
    axis: str = "edge_0"
    thickness: float | None = Field(default=None, gt=0)
    length: float | None = Field(default=None, gt=0)
    leg_a: float | None = Field(default=None, gt=0)
    leg_b: float | None = Field(default=None, gt=0)


class LoftOp(BaseModel):
    """Loft between closed profiles for a hopper/transition solid."""

    kind: Literal["loft"] = "loft"
    profile: str
    top_profile: str
    height: float = Field(gt=0)
    thickness: float = Field(gt=0)


class SheetTrayOp(BaseModel):
    """Open sheet tray with a bottom and four formed flanges."""

    kind: Literal["sheet_tray"] = "sheet_tray"
    profile: str
    wall_height: float = Field(gt=0)
    thickness: float = Field(gt=0)
    radius: float = Field(default=1.0, gt=0)


Op = Annotated[
    Union[ExtrudeOp, RevolveOp, SheetBendOp, LoftOp, SheetTrayOp],
    Field(discriminator="kind"),
]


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


class PartCandidate(BaseModel):
    """One labeled manufacturable part discovered on a source sheet."""

    id: str
    label: str
    page: int = Field(default=1, ge=1)
    bbox: list[float] | None = None
    ocr_excerpt: str = ""


class SourceView(BaseModel):
    """Drawing-view provenance used for cross-view constraint fusion."""

    id: str
    kind: View = View.UNKNOWN
    page: int = Field(default=1, ge=1)
    bbox: list[float] | None = None
    entity_ids: list[str] = Field(default_factory=list)


RELATIONSHIP_TYPES = (
    "concentric",
    "tangent",
    "parallel",
    "perpendicular",
    "horizontal",
    "vertical",
    "coincident",
    "symmetric",
    "equal",
    "aligned",
)


class Relationship(BaseModel):
    """A detected geometric/engineering relationship between entities/features
    (concentric, tangent, parallel, symmetric, …). Advisory + HITL — carried so
    symmetry/concentricity survive extraction; never a hard geometry gate."""

    model_config = ConfigDict(extra="allow")
    id: str
    type: str  # one of RELATIONSHIP_TYPES (kept loose — carry unknowns)
    members: list[str] = Field(default_factory=list)  # entity/feature ids
    note: str = ""
    bbox: list[float] | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: str | None = None
    status: str = "proposed"


class Manufacturing(BaseModel):
    """Typed manufacturing metadata promoted out of the loose ``metadata`` dict:
    material, units, surface finish, tolerance, GD&T, heat treatment, thread
    specs, revision, part number, general notes. Additive — extraction/merge fill
    it and the loose ``metadata`` mirror is kept for backward compatibility."""

    model_config = ConfigDict(extra="allow")
    material: str | None = None
    units: str | None = None
    surface_finish: str | None = None
    tolerance: str | None = None
    gdt: list[str] = Field(default_factory=list)
    heat_treatment: str | None = None
    thread_specs: list[str] = Field(default_factory=list)
    revision: str | None = None
    part_number: str | None = None
    general_notes: list[str] = Field(default_factory=list)


class SketchIR(BaseModel):
    units: Units = Units.MM
    view: View = View.FRONT
    entities: list[Entity] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    features: list[Feature] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    ops: list[Op] = Field(default_factory=list)
    annotations: list[SketchAnnotation] = Field(default_factory=list)
    manufacturing: Manufacturing = Field(default_factory=Manufacturing)
    parts: list[PartCandidate] = Field(default_factory=list)
    selected_part_id: str | None = None
    views: list[SourceView] = Field(default_factory=list)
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
            if isinstance(op, LoftOp) and op.top_profile not in ids:
                raise ValueError(f"loft top_profile {op.top_profile!r} not found in entities")
        for f in self.features:
            if isinstance(f, HoleFeature) and f.diameter <= 0:
                raise ValueError(f"hole {f.id} diameter must be positive")
        part_ids = {p.id for p in self.parts}
        if self.selected_part_id and self.selected_part_id not in part_ids:
            raise ValueError(f"selected_part_id {self.selected_part_id!r} not found in parts")
        for view in self.views:
            missing = set(view.entity_ids) - ids
            if missing:
                raise ValueError(f"view {view.id!r} references missing entities: {sorted(missing)}")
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


def _scrub_invalid_geometry(data: dict) -> tuple[dict, list[ClarifyItem]]:
    """Drop non-positive hole/cutout dims before Pydantic — return needs_clarify, not failed."""
    out = dict(data)
    extra: list[ClarifyItem] = []
    clean_features: list[dict] = []
    for f in out.get("features") or []:
        if not isinstance(f, dict):
            continue
        kind = str(f.get("kind") or "").strip().lower()
        if kind == "hole":
            try:
                dia = float(f.get("diameter") or 0)
            except (TypeError, ValueError):
                dia = 0.0
            if dia <= 0:
                extra.append(
                    ClarifyItem(
                        code="hole_diameter",
                        message_en="Hole diameter missing or invalid — enter a positive diameter.",
                        message_ja="穴径が未設定または不正です — 正の値を入力してください。",
                    )
                )
                continue
            clean_features.append(f)
            continue
        if kind == "rect_cutout":
            try:
                w, h = float(f.get("width") or 0), float(f.get("height") or 0)
            except (TypeError, ValueError):
                w, h = 0.0, 0.0
            if w <= 0 or h <= 0:
                extra.append(
                    ClarifyItem(
                        code="rect_cutout",
                        message_en="Rectangular cutout dimensions invalid — review cutout width/height.",
                        message_ja="角穴/開口の寸法が不正です — 幅と高さを確認してください。",
                    )
                )
                continue
            clean_features.append(f)
            continue
        if kind == "feature":
            clean_features.append(f)
            continue
        # Any other detected engineering feature (chamfer/counterbore/slot/thread/…):
        # CARRY it as a semantic feature — never reject the whole IR, never silently
        # drop it (HITL doctrine: low confidence → status=proposed, not removal).
        carried = {**f, "kind": "feature", "feature_type": kind or "unknown"}
        carried.setdefault("status", "proposed")
        clean_features.append(carried)
    out["features"] = clean_features

    clean_dims: list[dict] = []
    for dim in out.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        try:
            val = float(dim.get("value") or 0)
        except (TypeError, ValueError):
            val = 0.0
        if val <= 0:
            extra.append(
                ClarifyItem(
                    code="dimension_value",
                    message_en=f"Dimension {dim.get('id', '?')} must be positive.",
                    message_ja=f"寸法 {dim.get('id', '?')} は正の値が必要です。",
                )
            )
            continue
        dtype = str(dim.get("type") or "").strip().lower()
        if dtype not in ("linear", "diameter", "radius", "dimension"):
            # Carry engineering dimension semantics (angular/thickness/depth/pitch/…)
            # instead of rejecting the IR or losing them as generic linear numbers.
            dim = {**dim, "type": "dimension", "dim_type": dtype or "linear"}
        clean_dims.append(dim)
    out["dimensions"] = clean_dims
    return out, extra


def parse_sketch_ir(data: dict) -> ValidationResult:
    """Parse and validate SketchIR; fail-closed with error list."""
    scrubbed, scrub_clarify = _scrub_invalid_geometry(data)
    try:
        ir = SketchIR.model_validate(scrubbed)
    except Exception as exc:  # noqa: BLE001 — surface all validation failures
        if scrub_clarify:
            return ValidationResult(ok=False, clarify=scrub_clarify, errors=[str(exc)])
        return ValidationResult(ok=False, errors=[str(exc)])

    clarify = list(ir.clarify) + scrub_clarify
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
