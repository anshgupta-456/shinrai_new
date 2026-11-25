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
    """Drawing-view kinds.

    v2 (§4.5) adds the four that a real sheet carries and v1 collapsed to UNKNOWN.
    That collapse was not cosmetic: a SECTION is the only view that shows a blind
    depth or a counterbore floor, and a DETAIL is where the small features are
    dimensioned. Calling them "unknown" threw away the one label that says which
    view to believe about internal geometry.
    """

    FRONT = "front"
    TOP = "top"
    SIDE = "side"
    SECTION = "section"
    DETAIL = "detail"
    AUX = "aux"
    ISOMETRIC = "isometric"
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


class LineSegment(BaseModel):
    """A straight run to ``to``. The start is the previous segment's end."""

    kind: Literal["line"] = "line"
    to: Vec2


class ArcSegment(BaseModel):
    """A circular arc to ``to`` of the given radius.

    ``sweep`` is the direction of travel and ``large`` selects which of the two arcs
    of that radius is meant — the same two bits SVG needs, for the same reason: a
    start point, an end point and a radius describe up to four arcs, and picking one
    by convention would silently model a different part than the drawing shows.
    """

    kind: Literal["arc"] = "arc"
    to: Vec2
    radius: float = Field(gt=0)
    sweep: Literal["cw", "ccw"] = "ccw"
    large: bool = False


PathSegment = Annotated[Union[LineSegment, ArcSegment], Field(discriminator="kind")]


class PathEntity(BaseModel):
    """A profile as an edge loop — §4.1, the representation ceiling lifted.

    v1 could say ``rect``, ``circle`` or ``polygon``. A stepped shaft's half-profile,
    an L-plate, a slotted outline and a filleted corner are none of those, so parts
    that are ordinary on a shop floor were UNREPRESENTABLE: no model upgrade could
    have fixed them, because there was nowhere to put the answer.

    ``rect``/``circle``/``polygon`` remain — they are sugar for the common cases and
    every existing document keeps parsing unchanged.
    """

    kind: Literal["path"] = "path"
    id: str
    start: Vec2 = Field(default=[0.0, 0.0])
    closed: bool = True
    segments: list[PathSegment] = Field(min_length=1)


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
    Union[RectEntity, CircleEntity, PolygonEntity, PathEntity, LineEntity, ArcEntity],
    Field(discriminator="kind"),
]


class Tolerance(BaseModel):
    """A dimension's permitted deviation — §4.4.

    Either a numeric band (``+0.1 / -0.05``, and ``±0.1`` is that band with both
    fields set) or an ISO fit class (``H7``). Carried, never invented: an absent
    tolerance is absent, not "general tolerance assumed", because a tolerance the
    pipeline supplied is a manufacturing instruction nobody on the drawing wrote.

    It does not move geometry. The nominal value is still the number the solid is
    built from; the band travels with it so the quote, the inspection sheet and the
    operator's review see what the drawing actually demanded.
    """

    model_config = ConfigDict(extra="allow")
    plus: float | None = None
    minus: float | None = None
    fit: str | None = None
    note: str = ""

    @model_validator(mode="after")
    def at_least_one_term(self) -> Tolerance:
        if self.plus is None and self.minus is None and not (self.fit or "").strip():
            raise ValueError("tolerance carries neither a band nor a fit class")
        return self


# ── dimension provenance ──────────────────────────────────────────────────────
# Where a geometric dimension's NUMBER came from, stamped by the pipeline stage that
# produced it — never accepted from a model. This exists because of a measured defect
# (STL-RESCORE-2026-09-04): the resolver had to choose between a labeled `w=495` and an
# `ocr_w=991` for the same edge and chose 991, because the only provenance it had was
# the id string and the only rule it could build on that was "prefer the larger". The
# customer's part was 495. The 991 was "the largest number anywhere on the sheet" —
# `merge.py` and `ir_from_constraints.py` both synthesise a plate span that way — so a
# size-preferring rule will pick that guess over a read callout every time, by
# construction. The rule needs to know HOW a number was obtained, and an id cannot say.
#
# TRUST: this field is written by `_normalize_vision_ir`, `merge`, `ir_from_constraints`
# and friends. A model that emits `source` in its own JSON is overwritten at ingest,
# because a model asserting that its guess is OCR evidence is a guess laundered as
# evidence — exactly what the field is meant to make impossible.
DimensionSource = Literal[
    "vlm",              # read off the page by the vision model and bound to a target
    "ocr_callout",      # a specific printed callout (φ, W×H, t=) parsed from OCR text
    "chain_sum",        # the sum of a run of numbers obeying the chain law
    "extent_guess",     # the two largest linears on the sheet, assumed to be the outline
    "ocr_positioned",   # an OCR number sitting in the outline's dimension band (dimension_binding)
    "ink_span",         # an OCR number ON the dimension line whose ends are the outline's edges
    "cv",               # measured from pixels by the deterministic CV lane
    "constraint_graph", # solved from other dimensions by the constraint graph
    "operator",         # typed or confirmed by a human in review
]


class LinearDimension(BaseModel):
    type: Literal["linear"] = "linear"
    id: str
    value: float = Field(gt=0)
    target: str  # e.g. "e1.w", "e1.h"
    tolerance: Tolerance | None = None
    source: DimensionSource | None = None


class DiameterDimension(BaseModel):
    type: Literal["diameter"] = "diameter"
    id: str
    value: float = Field(gt=0)
    target: str
    tolerance: Tolerance | None = None
    source: DimensionSource | None = None


class RadiusDimension(BaseModel):
    type: Literal["radius"] = "radius"
    id: str
    value: float = Field(gt=0)
    target: str
    tolerance: Tolerance | None = None
    source: DimensionSource | None = None


# Engineering dimension semantics beyond the core three. The deterministic
# resolver consumes linear/diameter/radius; SemanticDimension carries the rest
# (angular, thickness, depth, offset, center_distance, pitch, bolt-circle Ø …)
# so the semantics survive to HITL + the manufacturing view instead of being
# dropped or silently reclassified as a generic linear number.
SEMANTIC_DIMENSION_TYPES = (
    "angular",
    "angle",                 # v2 §4.4 — the word the drawing and the prompt use
    "thickness",
    "depth",
    "offset",
    "center_distance",
    "pitch",
    "bolt_circle_diameter",
    "pcd",                   # v2 §4.4 — the callout as it is written on JIS sheets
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
    tolerance: Tolerance | None = None


Dimension = Annotated[
    Union[LinearDimension, DiameterDimension, RadiusDimension, SemanticDimension],
    Field(discriminator="type"),
]


#: Where a feature's position came from -- see `HoleFeature.position_source` for what
#: each value means. One closed set for every positioned feature, so a value a builder
#: may emit for a hole is valid for a cut-out too.
PositionSource = Literal[
    "read",
    "vlm_proposed",
    "margin_pitch_chain",
    "chain_grid",
    "pitch_centred",
    "callout_layout",
    "midline_default",
    "snapped",
    "ink_measured",
]


class HoleFeature(BaseModel):
    kind: Literal["hole"] = "hole"
    id: str
    center: Vec2
    diameter: float = Field(gt=0)
    #: WHERE THE CENTRE CAME FROM. A dimension carries `source` and is ranked by it; a
    #: hole's position carried nothing, so a centre READ off the sheet and a centre this
    #: pipeline chose because it had to place the hole somewhere were indistinguishable
    #: in the IR, in the STEP, and to anyone downstream.
    #:
    #: MEASURED 2026-09-07: on complex_drawing_1 no lane can locate a hole -- dash-dot
    #: centreline intersections score no better than random lines of the same count
    #: (7/10 columns vs a 7.3/10 null), template matching lands 2 of 17, and the vision
    #: model 1 of 17 with a median miss of 27% of the short side. Positions this pipeline
    #: supplies on such a sheet are placeholders for a human, and they must say so.
    #:
    #: ``read`` -- derived from the drawing: a printed coordinate, a chain, or a pattern
    #: this kernel expanded from a printed P.C.D and count.
    #: ``vlm_proposed`` -- the vision model supplied it. Not the same thing: measured
    #: 2026-09-07 it places 1 hole of 17 within 2 % of true, and on normaldrawing_1 it
    #: returned one hole at that plate's exact centre.
    #: ``midline_default`` -- placed by this pipeline because nothing on the drawing
    #: located it: spaced along the plate's midline, or dropped on its centre.
    #: ``snapped`` -- moved onto the plate because the read position fell outside it.
    #: ``ink_measured`` -- the centre of a ring of the callout's stated diameter that is DRAWN on the
    #: page: a measurement of the drawing (good to about a tenth of a millimetre), not a printed number.
    #: ``margin_pitch_chain`` -- the sheet's own margin + pitch + margin added up to the
    #: overall span, which LOCATES every hole in the row. Stronger than a lay-out and
    #: weaker than a coordinate, so it is named rather than folded into either.
    #: ``chain_grid`` -- a chain on EACH axis, crossed. Each chain locates its own row
    #: or column; nothing on the drawing says there is a hole at every intersection of
    #: the two, so the places are this pipeline's arithmetic and the value is laid out.
    #: ``pitch_centred`` -- a centre-to-centre pitch was read and the row was centred on
    #: it. The spacing is the drawing's; the two end margins are this pipeline's
    #: arithmetic.
    #: ``callout_layout`` -- the sheet called out more than one kind of hole, so the
    #: COUNT and the SIZE are read and the places are not: no pitch on a drawing
    #: describes a row that mixes callouts. Weakest of the placed sources.
    #:
    #: This is a closed set, and a value outside it does not degrade the hole -- it
    #: fails validation and takes the WHOLE IR with it, so the job ships no geometry at
    #: all. `pitch_centred` was emitted for a fortnight by a reader whose own tests
    #: built dicts and never validated them; every drawing that stated a hole pitch
    #: produced `ir: null` (MEASURED 2026-09-11). Anything added to the builders must be
    #: added here, and tests/test_every_provenance_is_valid.py fails if it is not.
    position_source: PositionSource = "read"


#: The ``position_source`` values that mean THIS PIPELINE chose the place, because
#: nothing on the drawing located it. A part whose holes are laid out is a part whose
#: hole POSITIONS are a guess, however well its count and sizes were read, and it must
#: say so wherever it travels -- see `factory_ocr.stamp_complexity_clarify`.
#:
#: A subset of the Literal above by construction; `tests/test_every_provenance_is_valid`
#: holds it there.
#: ``chain_grid`` is here and ``margin_pitch_chain`` is not, and that is the whole
#: distinction: one chain along a row locates the holes IN that row, and two chains
#: crossed assert a hole at every intersection, which no drawing said. MEASURED
#: 2026-09-13 on 452-260702-100-KS-452: its a plate carries 7 holes -- two pairs
#: down the sides at x = 25 and 283, and three along the bottom at 74 / 154 / 234 -- and
#: crossing its two chains produced a tidy 3 x 2 grid of 6, none of them where the sheet
#: draws them, reported as read.
LAID_OUT_POSITION_SOURCES: frozenset[str] = frozenset(
    {"midline_default", "callout_layout", "chain_grid"}
)


class RectCutoutFeature(BaseModel):
    """Rectangular through-cut (window/slot) subtracted from the plate profile."""

    kind: Literal["rect_cutout"] = "rect_cutout"
    id: str
    corner: Vec2 = Field(default=[0.0, 0.0])
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    #: A window had no provenance at all, so one the vision model placed was cut as if
    #: it had been read, and satisfied the cut-out gate by existing (audit 2026-09-24, B3).
    position_source: PositionSource = "read"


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


#: How an op combines with the solid built so far — §4.3.
#:
#: v1 had ONE primary op and no boolean at all, so a pocket, a counterbored step or a
#: cut-out well was not "hard to express", it was inexpressible: the IR could name one
#: extrude and the emitters read exactly one. ``add``/``cut`` plus an ORDERED op list
#: is the whole feature-tree idea, and it is what CadQuery and OpenSCAD both already
#: want — ``union``/``difference``, in sequence.
#:
#: Default ``add`` so every v1 document means exactly what it meant before.
OpMode = Literal["add", "cut"]


class ExtrudeOp(BaseModel):
    kind: Literal["extrude"] = "extrude"
    profile: str
    height: float = Field(gt=0)
    op: OpMode = "add"


class RevolveOp(BaseModel):
    kind: Literal["revolve"] = "revolve"
    profile: str
    angle: float = Field(default=360.0, gt=0, le=360)
    op: OpMode = "add"


class SheetBendOp(BaseModel):
    """The forming record of a sheet-metal part: its section as legs joined by bends.

    The SOLID is the ``profile`` section extruded along the part (an ``extrude`` op of the same
    profile); this op says how that section was folded, which is what the flat pattern and the
    STEP's true bend arcs are rebuilt from (`factory_kernel.sheet_form`).

    ``legs`` (outside extents), ``turns_deg`` (signed, from flat; one per bend), ``start_deg`` and
    ``radii`` (inner, one per bend) describe ANY section -- L, channel, Z, hat, joggle. An older
    record carries only an L's ``leg_a`` / ``leg_b`` and one ``angle_deg``; both are read.
    """

    kind: Literal["sheet_bend"] = "sheet_bend"
    profile: str
    angle_deg: float = Field(default=90.0, gt=0, le=180)
    radius: float = Field(default=1.0, gt=0)
    axis: str = "edge_0"
    thickness: float | None = Field(default=None, gt=0)
    length: float | None = Field(default=None, gt=0)
    leg_a: float | None = Field(default=None, gt=0)
    leg_b: float | None = Field(default=None, gt=0)
    legs: list[float] | None = None
    turns_deg: list[float] | None = None
    start_deg: float | None = None
    radii: list[float] | None = None

    @model_validator(mode="after")
    def _a_chain(self) -> "SheetBendOp":
        if self.legs is None and self.turns_deg is None:
            return self
        legs, turns = self.legs or [], self.turns_deg or []
        if not legs or len(turns) != len(legs) - 1:
            raise ValueError("a bend chain needs one turn between each pair of legs")
        if any(not (v > 0) for v in legs):
            raise ValueError("every leg of a bend chain must be positive")
        if any(not (0 < abs(v) <= 180) for v in turns):
            raise ValueError("every bend of a chain must turn by more than 0 and at most 180 degrees")
        if self.radii is not None and (len(self.radii) != len(turns) or any(r < 0 for r in self.radii)):
            raise ValueError("a bend chain needs one non-negative radius per bend")
        return self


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


class ViewCorrespondence(BaseModel):
    """The same feature, seen in two views — §4.5.

    ``a`` and ``b`` are ``"<view_id>/<entity_or_feature_id>"``. This is the binding
    the cross-view solver needs: the front view supplies a profile, the side view
    supplies its depth, and without a statement that the two are the SAME thing the
    two readings are just two numbers on one sheet.

    Advisory and HITL, like ``Relationship``: a correspondence is evidence for the
    solver, never a licence to average two disagreeing dimensions.
    """

    model_config = ConfigDict(extra="allow")
    a: str
    b: str
    note: str = ""
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: str | None = None
    status: str = "proposed"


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


class SideCut(BaseModel):
    """A cut made through ONE FACE of an extruded section -- what the section cannot show.

    A formed part (a bracket) is carried as its L cross-section extruded along its length, so
    everything the drawing shows ON the web or the flange -- a rounded free corner, a hole in
    the flange -- is a cut across that extrusion, not a feature of the section's own plane.
    ``features`` cut along Z only; this cuts along X or Y, through the thickness of one leg.

    ``plane`` is the face the cut is made through: ``xz`` (normal Y -- the web) or ``yz``
    (normal X -- the flange). ``center`` / ``inward`` are in that plane's own (u, v) axes
    (``xz``: x, z; ``yz``: y, z); ``offset`` is where the cut starts along the normal and
    ``depth`` how far it goes. A ``corner_round`` removes the sliver outside the arc of
    ``radius`` tangent to both edges at ``center``, the material lying toward ``inward``
    (each component +1 or -1); a ``hole`` is a cylinder of ``diameter`` at ``center``.
    """

    #: ``leg`` -- a leg that is neither along x nor along y (a bend that is not 90°). The leg is
    #: given by ``origin`` (a point on its face, in the section's XY) and ``direction`` (along the
    #: leg); the cut goes through it along the leg's left normal. ``center`` is then ``(a, z)``:
    #: ``a`` mm along the leg from ``origin`` and ``z`` along the part.
    #: ``rect`` -- a rectangular window of ``size`` (along u, along v) centred at ``center``.
    kind: Literal["corner_round", "hole", "rect"]
    plane: Literal["xz", "yz", "leg"]
    offset: float
    depth: float = Field(gt=0)
    center: list[float] = Field(min_length=2, max_length=2)
    radius: float | None = Field(default=None, gt=0)
    diameter: float | None = Field(default=None, gt=0)
    inward: list[float] | None = None
    size: list[float] | None = None
    origin: list[float] | None = None
    direction: list[float] | None = None
    id: str | None = None
    source: str | None = None

    @model_validator(mode="after")
    def _complete(self) -> "SideCut":
        if self.kind == "corner_round":
            if self.radius is None or not self.inward or len(self.inward) != 2:
                raise ValueError("a corner_round needs a radius and an inward (+1/-1, +1/-1)")
            if any(abs(abs(float(c)) - 1.0) > 1e-9 for c in self.inward):
                raise ValueError("inward components must be +1 or -1")
            if self.plane == "leg":
                raise ValueError("a corner_round is only cut through an axis-aligned leg (xz / yz)")
        elif self.kind == "rect":
            if not self.size or len(self.size) != 2 or any(not (float(v) > 0) for v in self.size):
                raise ValueError("a rect side cut needs a positive size (along u, along v)")
        elif self.diameter is None:
            raise ValueError("a side hole needs a diameter")
        if self.plane == "leg":
            o, d = self.origin or [], self.direction or []
            if len(o) != 2 or len(d) != 2 or abs((float(d[0]) ** 2 + float(d[1]) ** 2) ** 0.5 - 1.0) > 1e-4:
                raise ValueError("a cut through an inclined leg needs its origin and a unit direction")
        return self


#: Bumped when the IR gains constructs older readers cannot build. v1 documents omit
#: it and validate unchanged — every v2 addition is additive with a v1-shaped default,
#: which is the property the §4 goldens exist to hold.
SKETCH_IR_SCHEMA_VERSION = 2


class SketchIR(BaseModel):
    schema_version: int = SKETCH_IR_SCHEMA_VERSION
    units: Units = Units.MM
    view: View = View.FRONT
    entities: list[Entity] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    features: list[Feature] = Field(default_factory=list)
    side_cuts: list[SideCut] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    ops: list[Op] = Field(default_factory=list)
    annotations: list[SketchAnnotation] = Field(default_factory=list)
    manufacturing: Manufacturing = Field(default_factory=Manufacturing)
    parts: list[PartCandidate] = Field(default_factory=list)
    selected_part_id: str | None = None
    views: list[SourceView] = Field(default_factory=list)
    correspondences: list[ViewCorrespondence] = Field(default_factory=list)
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
        # §4.3 — a cut needs something to cut FROM. An op list that opens with a cut
        # is not a part with a hole in it; it is a hole, and every emitter would have
        # to invent the stock it was cut out of. Caught here rather than in three
        # emitters, because "the first op is a cut" is a fact about the document.
        if self.ops and getattr(self.ops[0], "op", "add") == "cut":
            raise ValueError("the first op is a cut: there is no solid to subtract from")
        view_ids = {v.id for v in self.views}
        for corr in self.correspondences:
            for side in (corr.a, corr.b):
                if "/" not in side:
                    raise ValueError(
                        f"correspondence {side!r} must be '<view_id>/<entity_id>'"
                    )
                vid, _, member = side.partition("/")
                if view_ids and vid not in view_ids:
                    raise ValueError(f"correspondence {side!r} names unknown view {vid!r}")
                if member not in ids and member not in {f.id for f in self.features}:
                    raise ValueError(f"correspondence {side!r} names unknown member {member!r}")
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


def _sole_profile(entities: list) -> str | None:
    """The one entity an unbound op can only have meant, or ``None`` when it is a guess.

    A single entity is unambiguous. With several, a closed profile is the only thing an
    extrude can act on, so one closed shape among construction lines is equally
    unambiguous; two of them are not, and this returns ``None`` rather than pick.
    """
    closed_kinds = {"rect", "circle", "polygon", "path", "profile", "ellipse"}
    ids = [
        str(e.get("id") or "")
        for e in entities
        if isinstance(e, dict) and str(e.get("id") or "")
    ]
    if len(ids) == 1:
        return ids[0]
    closed = [
        str(e.get("id"))
        for e in entities
        if isinstance(e, dict)
        and str(e.get("id") or "")
        and str(e.get("kind") or "").strip().lower() in closed_kinds
    ]
    return closed[0] if len(closed) == 1 else None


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

    # An op naming a profile that does not exist. `validate_references` raises on it, and
    # a raise here throws the WHOLE reading away.
    #
    # MEASURED 2026-09-07 on the customer corpus: the Qwen3.5-9B read easy_drawing_1 and
    # complex_drawing_2 and lost both to exactly this — "extrude profile 'bc1' not found
    # in entities" — so two sheets the model had read arrived downstream as no geometry at
    # all, and the OCR guess (282 x 80 for an a flange) shipped in their place. The
    # dangling name is a bookkeeping slip in the model's own answer, not evidence that the
    # shape it drew is wrong.
    #
    # So: bind the op to the one profile it can only have meant — the sole entity, or the
    # single largest closed one when the rest are construction lines — and say in the
    # clarify that this is what happened. When the choice is genuinely ambiguous, DROP the
    # op rather than guess which body was meant, and let the extrude-height and no-geometry
    # gates report the part as unfinished. Neither branch invents a shape.
    ids = [str(e.get("id") or "") for e in (out.get("entities") or []) if isinstance(e, dict)]
    ids = [i for i in ids if i]
    known = set(ids)
    clean_ops: list[dict] = []
    for op in out.get("ops") or []:
        if not isinstance(op, dict):
            continue
        prof = str(op.get("profile") or "").strip()
        if not prof or prof in known:
            clean_ops.append(op)
            continue
        # A CUT is never rebound. Its profile is the shape being REMOVED, so binding it
        # to the body it was going to be removed from subtracts the part from itself --
        # measured 2026-09-07 on complex_drawing_2, where two window cutouts the model
        # named but never drew became "extrude main_plate add; cut main_plate; cut
        # main_plate" and the 500 x 480 panel emitted as nothing at all. An add op has no
        # such reading: its profile is the body, and with one body there is no ambiguity.
        cut = str(op.get("op") or "add").strip().lower() == "cut"
        target = None if cut else _sole_profile(out.get("entities") or [])
        if target is None:
            extra.append(
                ClarifyItem(
                    code="op_profile_missing",
                    message_en=(
                        f"A {'cutout' if cut else 'feature'} named '{prof}' is called for but its "
                        "shape was never read from the drawing"
                        + (f" (shapes read: {', '.join(ids[:6])})" if ids else "")
                        + ". It is NOT in the model — draw or dimension it, then re-run."
                    ),
                    message_ja=(
                        f"「{prof}」という{'切り欠き' if cut else 'フィーチャ'}が指定されていますが、"
                        "その形状は図面から読み取れませんでした。モデルには含まれていません — "
                        "形状・寸法をご確認のうえ再実行してください。"
                    ),
                )
            )
            continue
        extra.append(
            ClarifyItem(
                code="op_profile_rebound",
                message_en=(
                    f"{op.get('kind', 'op')} named profile '{prof}', which was never declared; "
                    f"applied to '{target}', the only shape it can mean. Confirm this is right."
                ),
                message_ja=(
                    f"{op.get('kind', 'op')} の参照先「{prof}」は未定義のため、唯一該当する形状"
                    f"「{target}」に適用しました。ご確認ください。"
                ),
            )
        )
        clean_ops.append({**op, "profile": target})
    out["ops"] = clean_ops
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
