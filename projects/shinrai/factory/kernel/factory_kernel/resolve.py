"""Resolve SketchIR dimensions onto concrete geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from factory_kernel.ir import (
    CircleEntity,
    ExtrudeOp,
    HoleFeature,
    PathEntity,
    REALIZED_FEATURE_TYPES,
    RectCutoutFeature,
    RectEntity,
    SemanticFeature,
    SketchIR,
    PolygonEntity,
)
from factory_kernel.paths import path_extent, path_points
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
class ResolvedPath:
    """A v2 edge-loop profile, flattened once (§4.1).

    Kept separate from ``polygons`` rather than folded into it, because the two mean
    different things to the guards below: a polygon is a profile the extractor stated
    vertex by vertex, while a path may carry arcs, and ``closed`` records whether the
    loop the drawing showed actually closes. Flattening it into the polygon list would
    make an open path look like a closed outline and silently gain an edge.
    """

    id: str
    points: list[tuple[float, float]]
    closed: bool


@dataclass
class ResolvedOp:
    """One entry of the ordered feature tree (§4.3).

    ``mode`` is ``add`` or ``cut``. v1 had one primary op and the emitters read
    exactly one, so a pocket or a cut-out well was not merely awkward — there was
    nowhere in the IR to say it. The list is ORDERED because booleans are: cutting
    then adding is a different part from adding then cutting.
    """

    kind: str
    profile: str
    mode: str
    height: float | None = None
    angle: float | None = None
    top_profile: str | None = None
    thickness: float | None = None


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
    paths: list[ResolvedPath] = field(default_factory=list)
    #: Cuts through one face of an extruded section (`ir.SideCut`), passed through as-is.
    side_cuts: list[Any] = field(default_factory=list)
    #: The ordered op list (§4.3). The ``extrude_*``/``revolve_*`` fields below remain
    #: the BASE solid, unchanged in meaning and in how they are picked, so every v1
    #: document and every existing consumer behaves exactly as before; ``ops`` is what
    #: a multi-op v2 part needs and it is empty for a v1 one.
    ops: list[ResolvedOp] = field(default_factory=list)
    extrude_profile: str | None = None
    extrude_height: float | None = None
    revolve_profile: str | None = None
    revolve_angle: float | None = None
    preview_solidified: bool = False


def _primary_profile_id(ir: SketchIR) -> str | None:
    """Pick the main 2D profile entity for preview extrude.

    ``path`` is checked LAST rather than first, deliberately. A v1 document that also
    happens to carry a path (an outline the extractor traced beside the rect it also
    proposed) must keep choosing the rect it chose before v2 existed; a genuinely
    path-only part has no rect/polygon/circle to find, so it still lands here.
    """
    for kind in ("rect", "polygon", "circle", "path"):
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
    if isinstance(ent, PathEntity):
        min_x, min_y, max_x, max_y = path_extent(ent)
        return min(max_x - min_x, max_y - min_y)
    return None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


#: Dimension targets that name the SHEET rather than a shape on it. A drawing states
#: its thickness against one of these, so a dimension pointing here is fully applied
#: even though no entity carries the name -- which is why anything asking "does this
#: target exist?" has to ask here first. `verify._dimensioned_but_unmodelled` did not,
#: and read `ocr_thickness -> thickness` as a hole the reader saw and failed to place:
#: true of 8 of the 10 corpus drawings (2026-09-13), and the one that pushed
#: 596-260702-3147-BIN over the underfit gate.
SHEET_TARGETS = frozenset({"thickness", "t", "depth", "extrude", "height"})


#: The id prefix `combine_page_irs` gives every part of a joined document (`p1_`,
#: `p1b_`). A page's `thickness` becomes `p1_thickness` there, and is still the sheet.
_JOINED_PART_PREFIX = re.compile(r"^p\d+[a-z]?_")


def names_the_sheet(target: str) -> bool:
    """Whether ``target`` states something about the sheet rather than about a shape."""
    low = str(target or "").strip().lower()
    # Once per page in a joined document: `p1_thickness` names page 1's sheet, not a
    # feature called `p1_thickness` the reader skipped (a customer sheet, 2026-09-25,
    # where it counted as one of two phantom holes behind `feature_count_underfit`).
    low = _JOINED_PART_PREFIX.sub("", low)
    return low in SHEET_TARGETS or low.endswith(".t")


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
        if names_the_sheet(dim.target):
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


# How much a dimension's number is worth when two of them disagree about one edge.
# Higher wins. The ORDER is the finding of STL-RESCORE-2026-09-04: a number that was
# READ off the sheet and bound to a target outranks a number that was ASSUMED to be
# the outline because it was the biggest one around. `extent_guess` sits at the bottom
# on purpose — it is the "two largest linears" heuristic from merge.py and
# ir_from_constraints.py, and on a busy JA scan the two largest numbers were 991 and
# 911 on a part that is 495 x 660. A rule that ranked by SIZE could not express that
# the smaller reading was the better one; a rule that ranks by HOW the number was
# obtained can.
_EVIDENCE_RANK: dict[str | None, int] = {
    "operator": 6,
    "ocr_callout": 5,      # TRUST: a printed φ / W×H / t= that OCR actually read
    # The vision model's own number sits BELOW a printed callout and an ink span, beside a
    # positioned OCR reading and a CV measurement. At 5 it tied a number OCR actually read,
    # and a tie went to the larger value -- so a model misread could outvote the print
    # (audit 2026-09-24, K2). Measured: it places 1 hole in 17 within 2 %.
    "vlm": 4,              # a read callout the vision model bound to this target
    "ink_span": 5,         # a number ON the dimension line whose ends are the outline's edges
    # The sum of a run of numbers that obeys the chain law (dimension_chain). Several
    # readings plus a geometric proof that they are consecutive segments of one span, so
    # it stands beside a single read callout rather than under it. It only reaches an
    # edge at all after `cross_check` has refused to let it overrule a printed number.
    "chain_sum": 5,
    "ocr_positioned": 4,   # an OCR number sitting in the outline's dimension band (dimension_binding)
    # A span from the FULL-INK fallback, for a sheet whose weights do not separate. It
    # passed the geometric test and nothing else vouched for it, so it ranks below a
    # positioned reading rather than beside a weight-verified one. Measured 2026-09-06:
    # ranked as `ink_span` it took normaldrawing_1 from 8.3 % error (1150 x 550, exactly
    # what the sheet states) to 71.7 % by displacing that positioned reading.
    "ink_span_full": 3,
    "cv": 4,               # measured from pixels
    "constraint_graph": 3, # solved from other read numbers
    "extent_guess": 1,     # "the largest numbers on the sheet" — an assumption
}
_RANK_UNSTAMPED_LABELED = 2  # no `source`, a labeled id: better than a guess, worse than a read
_RANK_EXTENT = _EVIDENCE_RANK["extent_guess"]


def _evidence_rank(source: str | None, dim_id: str) -> int:
    """Rank a candidate. Unstamped dimensions (older jobs, operator PATCHes, tests
    built by hand) fall back to what the id can say, which is the pre-provenance
    heuristic and nothing more: `ocr_w`/`ocr_h` were always the extent guess, any other
    `ocr_*` was a parsed callout, and anything else was a labeled reading — which is
    why an unstamped label must still outrank an unstamped guess."""
    if source in _EVIDENCE_RANK:
        return _EVIDENCE_RANK[source]
    if dim_id.startswith("ocr_"):
        # UNSTAMPED `ocr_*` — an older job or a hand-built IR. The first draft ranked
        # these as read callouts (5), above an unstamped label (2), and on the
        # documented underfit shape (outer circle Ø2, d1=100, ocr_d1=9) a Ø100 disk
        # resolved to Ø9. Unstamped means the id is all we have, and the pre-provenance
        # rule was always "labeled preferred": every unstamped ocr_* ranks as a guess.
        # A STAMPED `ocr_callout` still outranks an unstamped label — the producers
        # stamp now, so this branch is only ever legacy data.
        return _RANK_EXTENT
    return _RANK_UNSTAMPED_LABELED


ViewScorer = Callable[[SketchIR], float]
_SCORER_MAX_CALLS = int(os.environ.get("FACTORY_EDGE_SCORER_MAX_CALLS", "8"))


def _candidate_with_edge(ir: SketchIR, eid: str, prop: str, value: float) -> SketchIR:
    """This IR with ONE edge decided: the entity set to ``value`` and every dimension
    that competes for that edge removed, so resolving the copy keeps the decision."""
    cand = ir.model_copy(deep=True)
    for ent in cand.entities:
        if ent.id == eid and isinstance(ent, RectEntity):
            if prop == "w":
                ent.width = value
            elif prop == "h":
                ent.height = value
        elif ent.id == eid and isinstance(ent, CircleEntity) and prop == "d":
            ent.diameter = value
    target = f"{eid}.{prop}" if prop in ("w", "h") else eid
    cand.dimensions = [d for d in cand.dimensions if d.target != target]
    return cand


def _arbitrate_by_ink(
    ir: SketchIR, eid: str, prop: str, options: list[float],
    scorer: ViewScorer | None, budget: dict[str, int],
) -> float | None:
    """Ask the drawing which of ``options`` it is. ``None`` means "no opinion".

    §6 / §10: re-projection BEFORE the edge is committed. Consulted only where the
    evidence rule is already guessing — never where provenance decides, because the
    resolver must not become a search over the ink for whatever fits. Fail-soft: a
    scorer that raises, runs out of budget, or cannot separate the options leaves the
    deterministic answer in place.
    """
    if scorer is None or len(set(options)) < 2:
        return None
    if budget["calls"] + len(options) > _SCORER_MAX_CALLS:
        return None
    try:
        scored = []
        for value in options:
            budget["calls"] += 1
            scored.append((scorer(_candidate_with_edge(ir, eid, prop, value)), value))
    except Exception:  # noqa: BLE001 — the ink's opinion is advisory
        return None
    best_iou, best_value = max(scored)
    # A tie is not an opinion.
    if sum(1 for iou, _ in scored if abs(iou - best_iou) < 1e-9) > 1:
        return None
    return best_value


#: A pitch-circle / bolt-circle diameter names the circle a HOLE PATTERN sits on. It is
#: a datum for the pattern readers, never the bore of a circle entity it happens to be
#: bound to. MEASURED 2026-09-12: `pcd = 85 -> circle_center` on an a flange
#: turned its Ø12 centre hole into an 85 mm one.
PCD_DATUM_ID = re.compile(r"p\.?c\.?d|bolt.?circle|\bbcd\b", re.IGNORECASE)


def _apply_dimensions(ir: SketchIR, view_scorer: ViewScorer | None = None) -> None:
    """Apply dimension overrides to entities (mutates copy via rebuild — caller passes fresh IR).

    When multiple dims target the same property, prefer the one with the STRONGER
    EVIDENCE, and only among equals fall back to the older "larger credible edge"
    tie-break. The previous rule preferred the larger number outright, which is the
    wrong property: the extent guess is large by construction, so it won every time.

    ``view_scorer`` (§6 / §10) lets the drawing's own ink arbitrate the two places the
    rule is still guessing; ``None`` leaves it byte-for-byte deterministic.
    """
    budget = {"calls": 0}
    entity_map = {e.id: e for e in ir.entities}
    # `inner.w` / `inner.h` / `inner.x` / `inner.y` -- the dimensions of a rectangular
    # CUTOUT, which is a feature and not an entity, so the entity lookup below missed
    # them: a 50 x 50 sketch's four window numbers were skipped here, reported
    # `unresolved` by the tolerance table and counted as four hard mismatches plus
    # "not a rectangle" -- on a window cut exactly where the sketch put it (MEASURED
    # 2026-09-11).
    cutout_map = {f.id: f for f in ir.features if isinstance(f, RectCutoutFeature)}
    cut_props: dict[tuple[str, str], list[tuple[float, str, str | None]]] = {}
    # Collect candidates per (entity_id, prop) then pick best.
    rect_w: dict[str, list[tuple[float, str, str | None]]] = {}
    rect_h: dict[str, list[tuple[float, str, str | None]]] = {}
    circle_d: dict[str, list[tuple[float, str, str | None]]] = {}
    # The evidence rank that last set each hole's diameter. Hole diameters were assigned
    # in LIST ORDER, so the last dimension won -- an operator's corrected Ø13 was reverted
    # by the merge's `ocr_hole_d` appended after it (audit 2026-09-24, D3). A later
    # dimension may now replace a diameter only with evidence at least as strong.
    hole_rank: dict[str, int] = {}

    def _set_hole_diameter(f: Any, val: float, dim: Any) -> None:
        rank = _evidence_rank(getattr(dim, "source", None), str(getattr(dim, "id", "") or ""))
        if (0.8 <= val <= 50.0 or f.diameter <= 0) and rank >= hole_rank.get(f.id, -1):
            f.diameter = val
            hole_rank[f.id] = rank

    for dim in ir.dimensions:
        target = dim.target
        dim_id = str(getattr(dim, "id", "") or "")
        dim_type = str(getattr(dim, "type", "") or "")
        source = getattr(dim, "source", None)
        if "." in target:
            eid, prop = target.split(".", 1)
            # `hN.dia` is how the vision lane spells a hole's diameter, and it was the
            # one dotted target this branch did not know: `entity_map` holds entities,
            # a hole is a feature, so the lookup missed and the dimension was skipped --
            # never applied, and never resolvable downstream. MEASURED 2026-09-11 on
            # KS-225: two Ø18 callouts the model read correctly came back as
            # `dimension_mismatch` (hard) with `resolved: None`. Same rule as the
            # un-dotted `target: h1` form below, so the two spellings cannot diverge.
            if prop in ("d", "dia", "diameter"):
                val = float(dim.value)
                if dim_type == "radius":
                    val = val * 2.0
                placed = False
                for f in ir.features:
                    if f.id == eid and isinstance(f, HoleFeature):
                        _set_hole_diameter(f, val, dim)
                        placed = True
                        break
                if not placed:
                    ent_c = entity_map.get(eid)
                    if isinstance(ent_c, CircleEntity):
                        circle_d.setdefault(eid, []).append((val, dim_id, source))
                continue
            if eid in cutout_map and prop in ("w", "h", "x", "y", "corner.x", "corner.y"):
                cut_props.setdefault((eid, prop[-1]), []).append(
                    (float(dim.value), dim_id, source)
                )
                continue
            ent = entity_map.get(eid)
            if ent is None or not isinstance(ent, RectEntity):
                continue
            if prop == "w":
                rect_w.setdefault(eid, []).append((float(dim.value), dim_id, source))
            elif prop == "h":
                rect_h.setdefault(eid, []).append((float(dim.value), dim_id, source))
        else:
            ent = entity_map.get(target)
            if ent is None:
                for f in ir.features:
                    if f.id == target and isinstance(f, HoleFeature):
                        val = float(dim.value)
                        if dim_type == "radius":
                            val = val * 2.0
                        # A `diameter` (or radius) SAYS it is the bore. A bare `linear`
                        # on a hole id says only that some number belongs to this hole --
                        # its x, its y, its pitch, or its size -- and the vision lane
                        # emits all four that way. Taking every plausible-looking one as
                        # the bore meant the LAST one won: MEASURED 2026-09-11 on
                        # RK01-00-002, `d1=6 -> h1`, `c1=38 -> h1`, `y1=65 -> h1` gave a
                        # Ø38 hole in a 38 mm-wide plate (the 38 was its x-coordinate).
                        # A linear may FILL a diameter nobody has set; it never replaces one.
                        if dim_type in ("diameter", "radius"):
                            _set_hole_diameter(f, val, dim)
                        elif f.diameter <= 0 and 0.8 <= val <= 50.0:
                            f.diameter = val
                continue
            if isinstance(ent, CircleEntity) and dim_type in ("diameter", "linear", "radius"):
                if PCD_DATUM_ID.search(dim_id):
                    continue          # a bolt circle is not this circle's bore
                val = float(dim.value)
                if dim_type == "radius":
                    val = val * 2.0
                circle_d.setdefault(target, []).append((val, dim_id, source))

    def _pick_edge(
        cands: list[tuple[float, str, str | None]], current: float,
        *, eid: str = "", prop: str = "",
    ) -> float:
        if not cands:
            return current
        ranked = [(_evidence_rank(src, i), v, i) for v, i, src in cands]
        top = max(r for r, _, _ in ranked)
        pool = [v for r, v, _ in ranked if r == top]
        # Is the entity's CURRENT size itself the extent guess? merge and
        # ir_from_constraints write the guess into the entity AND emit it as a
        # candidate, so when it is, it appears here as an extent_guess equal to
        # `current`. That is the one case where measuring the best evidence against
        # the entity and refusing anything under 0.9x is not a guard but the bug: on
        # the measured drawing `current` was 991 for that exact reason, and the 495
        # the vision model had read was thrown out for being smaller than a guess.
        entity_is_guess = any(
            r == _RANK_EXTENT and abs(v - current) <= 1e-6 for r, v, _ in ranked
        )
        # Among the strongest evidence, one that agrees with the entity (±20 %) is
        # kept over a larger sibling — a multi-view sheet often carries a bigger
        # number for the same edge that belongs to another view.
        if top >= _EVIDENCE_RANK["operator"]:
            # A number a human typed is the decision, not a candidate. The guard
            # below reasons about MACHINE readings; applying it here refused an
            # operator's 495 for being smaller than the 991 they had just corrected —
            # the guess was gone from the candidate list, so nothing could tell the
            # rule that the entity it was defending was the thing being overruled.
            return max(pool)
        # TWO SOURCES OF EQUAL STANDING, TWO NUMBERS: record it. Within the top rank the
        # larger reading won and nothing said so, and verify then suppressed the loser's
        # row as "noise once one value is bound" -- a rule written for duplicate OCR
        # labels, not for an OCR label and a model reading that disagree (audit
        # 2026-09-24, D1). Same-source duplicates are left alone; >2 % apart only.
        top_srcs = {str(src or "") for v, i, src in cands if _evidence_rank(src, i) == top}
        if len(top_srcs) > 1 and max(pool) > 0 and (max(pool) - min(pool)) > 0.02 * max(pool):
            meta = ir.metadata if isinstance(ir.metadata, dict) else None
            if meta is not None:
                conflicts = dict(meta.get("edge_conflicts") or {})
                conflicts[f"{eid}.{prop}"] = {
                    "values": sorted({round(v, 4) for v in pool}),
                    "sources": sorted(top_srcs),
                }
                meta["edge_conflicts"] = conflicts
        if current > 0:
            close = [v for v in pool if abs(v - current) / current < 0.2]
            if close:
                return max(close)
        best = max(pool)
        distinct = sorted(set(pool))
        if len(distinct) > 1:
            # Equal evidence, different numbers, none agreeing with the entity: the
            # rule's tie-break is "larger". This is the first place the ink may know
            # better — ask, and only overrule when it has an opinion.
            by_ink = _arbitrate_by_ink(ir, eid, prop, distinct, view_scorer, budget)
            if by_ink is not None:
                return by_ink
        # Otherwise the strongest evidence wins outright when the entity has nothing
        # independent to say (it is tiny, unset, or the guess itself). When the entity
        # IS independent evidence — a vision-model topology — a lone much-smaller
        # candidate is more often a detail callout mis-bound to the outline than a
        # correction, and the entity is kept; §6 re-projection is the check on that —
        # and this is the second place it is asked, before the edge is committed.
        if entity_is_guess or current <= 0 or current < 10 or best >= current * 0.9:
            return best
        by_ink = _arbitrate_by_ink(ir, eid, prop, [current, best], view_scorer, budget)
        return by_ink if by_ink is not None else current

    for eid, cands in rect_w.items():
        ent = entity_map.get(eid)
        if isinstance(ent, RectEntity):
            ent.width = _pick_edge(cands, float(ent.width), eid=eid, prop="w")
    for eid, cands in rect_h.items():
        ent = entity_map.get(eid)
        if isinstance(ent, RectEntity):
            ent.height = _pick_edge(cands, float(ent.height), eid=eid, prop="h")
    for eid, cands in circle_d.items():
        ent = entity_map.get(eid)
        if isinstance(ent, CircleEntity):
            ent.diameter = _pick_edge(cands, float(ent.diameter), eid=eid, prop="d")
    for (eid, prop), cands in cut_props.items():
        cut = cutout_map[eid]
        current = {
            "w": float(cut.width), "h": float(cut.height),
            "x": float(cut.corner[0]), "y": float(cut.corner[1]),
        }[prop]
        val = _pick_by_evidence(cands, current)
        if prop in ("w", "h") and val <= 0:
            continue
        if prop == "w":
            cut.width = val
        elif prop == "h":
            cut.height = val
        elif prop == "x":
            cut.corner = [val, float(cut.corner[1])]
        else:
            cut.corner = [float(cut.corner[0]), val]


def _pick_by_evidence(
    cands: list[tuple[float, str, str | None]], current: float
) -> float:
    """The strongest-evidence candidate; among equals, the one nearest what is there.

    A cutout has no extent guess to defend against, so the outline's `_pick_edge`
    ceremony (guess detection, ink arbitration) does not apply -- but the evidence
    ranking still does: an operator's number beats a model's.
    """
    ranked = [(_evidence_rank(src, i), v) for v, i, src in cands]
    top = max(r for r, _ in ranked)
    pool = [v for r, v in ranked if r == top]
    return min(pool, key=lambda v: abs(v - current))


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


#: A thickness stamped with one of these sources is the part's depth as DRAWN or as a
#: human typed it — not a sheet gauge — and is not subject to the ≤ 50 mm gauge filter.
_DEPTH_SOURCES = ("operator", "ink_span", "cv")


def _stamped_thickness(ir: SketchIR) -> float | None:
    """The best stamped depth dimension, or None. ``operator`` beats ``ink_span`` beats
    ``cv`` by the usual rank; the largest wins a tie."""
    best: tuple[int, float] | None = None
    for dim in ir.dimensions:
        target = str(getattr(dim, "target", "") or "").lower()
        source = getattr(dim, "source", None)
        if source not in _DEPTH_SOURCES:
            continue
        if not (target in ("t", "thickness", "depth") or target.endswith(".t")):
            continue
        try:
            val = float(dim.value)
        except (TypeError, ValueError):
            continue
        if val <= 0:
            continue
        key = (_EVIDENCE_RANK.get(source, 0), val)
        if best is None or key > best:
            best = key
    return best[1] if best else None


def _thickness_by_profile(ir: SketchIR) -> dict[str, float]:
    """Thickness dimensions that NAME a profile, keyed by it: ``p1_plate.t`` -> 3.2.

    Only the dotted spelling, because that is the one that says whose thickness it is.
    A bare `t` or `thickness` is the document's, and belongs to whichever extrude has
    nothing of its own. Two dims naming the same profile disagree about it, so neither
    is used and the part falls back with the rest.
    """
    seen: dict[str, list[float]] = {}
    for dim in ir.dimensions:
        target = str(getattr(dim, "target", "") or "").strip().lower()
        if not target.endswith(".t"):
            continue
        profile = target[:-2]
        if not profile:
            continue
        try:
            val = float(dim.value)
        except (TypeError, ValueError):
            continue
        if val > 0:
            seen.setdefault(profile, []).append(val)
    out: dict[str, float] = {}
    for profile, vals in seen.items():
        if len(set(vals)) == 1:
            out[profile] = vals[0]
    return out


def _apply_thickness_to_extrude(ir: SketchIR) -> None:
    """Bind plate_thickness / t labels onto extrude height when credible.

    A stamped depth (the side view's span, or the operator) wins outright and is not
    gauge-filtered: a 191 mm block is 191 mm deep however many ``t=`` misreads the OCR
    carries. Only ADD extrudes take the thickness — a cut's depth is its own number —
    and the op is preserved, which the old rebuild silently reset to add."""
    # A THICKNESS THAT NAMES A PROFILE BELONGS TO THAT PROFILE. Taking the largest
    # thickness on the IR and stamping it onto every extrude is right for one part and
    # wrong for a sheet of several: each part states its own gauge, and a sheet holds
    # parts of different gauges all the time.
    #
    # MEASURED 2026-09-13 on 452-260702-100-KS-452, a three-page Metalman fax. Pages 1
    # and 3 were read correctly at t3.2 -- the sheet says `t3.2 切板` and `t3.2 L曲げ` --
    # and page 2's plate came back at 10. After the pages were joined, `max()` made all
    # three 10 mm, so two 3.2 mm plates were quoted at three times their material. The
    # operator saw `t=10` in the toolbar for a sheet that says 3.2 twice.
    own = _thickness_by_profile(ir)
    stamped = _stamped_thickness(ir)
    fallback: float | None = stamped
    if fallback is None:
        vals = _thickness_dim_values(ir)
        # Prefer the largest sheet-gauge candidate; conflicting OCR pairs (0.25 vs 0.5)
        # should not leave the solid on an unrelated preview height.
        fallback = max(vals) if vals else None
    if fallback is None and not own:
        return
    # A FORMED PROFILE EXTRUDES BY ITS LENGTH, NOT BY ITS GAUGE. An L or a Z is a
    # cross-section -- the wall thickness is already IN the polygon -- so its extrude is
    # the bar's length along the third axis, and stamping the sheet gauge onto it turns
    # a 2582 mm bar into a 3.2 mm stub. `merge.sanitize_plate_extrude` has skipped
    # polygon profiles for this reason all along; this pass never learned to.
    #
    # MEASURED 2026-09-14 on 452-260702-100-KS-452 pages 2 and 3, once they finally
    # formed: `l_profile` extruded 40 mm, overwritten here to 2.0 and 3.2.
    _formed = {
        str(getattr(e, "id", "") or "")
        for e in ir.entities
        if type(e).__name__ in ("PolygonEntity", "PathEntity")
    }
    plates = [
        op for op in ir.ops
        if isinstance(op, ExtrudeOp) and getattr(op, "op", "add") == "add"
        and str(getattr(op, "profile", "") or "") not in _formed
    ]
    read_t = _read_thickness(ir, others=_formed) if len(plates) == 1 else None
    for i, op in enumerate(ir.ops):
        if not isinstance(op, ExtrudeOp) or getattr(op, "op", "add") != "add":
            continue
        profile = str(getattr(op, "profile", "") or "")
        if profile in _formed:
            continue
        # Its own first, the document's only as a fallback -- so a part that states
        # nothing still gets a thickness, and one that states its own keeps it.
        height = own.get(profile, fallback)
        # ONE PART, TWO THICKNESSES: the drawing's reading beats the model's. The
        # dotted `<profile>.t` is how the VISION MODEL spells thickness, so on a single
        # plate it overrode the gauge OCR read -- the pipeline verified 3.2 and the job
        # shipped the model's 10 (audit 2026-09-24, C2; KS-452 page 2 read 10 on a
        # `t3.2` sheet). Single-body only: a joined sheet carries a gauge per part, and
        # the per-profile rule above exists for exactly that. The disagreement is
        # RECORDED either way -- OCR's gauge can itself be wrong (K-034) -- so the
        # operator decides, not the rank table.
        if read_t is not None and height is not None and abs(height - read_t) > 0.05 * max(height, read_t):
            proposed = height
            if _thickness_is_proposed(ir, profile, height):
                height = read_t
            meta = ir.metadata if isinstance(ir.metadata, dict) else None
            if meta is not None:
                meta["thickness_conflict_commit"] = {
                    "read": read_t, "proposed": proposed, "used": height,
                }
        if height is not None:
            ir.ops[i] = op.model_copy(update={"height": height})


_READ_THICKNESS_SOURCES = ("operator", "ink_span", "ocr_callout")
_PROPOSED_THICKNESS_SOURCES = frozenset({"vlm", "constraint_graph", "extent_guess", "cv", "designer"})


def _is_thickness_dim(dim: Any) -> bool:
    target = str(getattr(dim, "target", "") or "").strip().lower()
    return target in ("thickness", "t") or target.endswith(".t")


def _read_thickness(ir: SketchIR, others: "set[str] | None" = None) -> float | None:
    """The thickness the DRAWING gives: a typed, ink-measured or OCR-read dimension, in
    that order, else the harvested sheet gauge on the metadata.

    ``others``: profiles of OTHER bodies, whose own `.t` is about them and not about this one.
    MEASURED 2026-11-26 on 4586-HT: once its channel was formed, the one flat plate left was
    given the channel's 6 mm (`p1_l_profile.t`, OCR) over its own note's 4.
    """
    skip = {f"{o}.t".lower() for o in (others or set())}
    for source in _READ_THICKNESS_SOURCES:
        vals = sorted({
            float(d.value) for d in ir.dimensions
            if _is_thickness_dim(d) and str(getattr(d, "source", "") or "") == source
            and float(d.value or 0) > 0
            and str(getattr(d, "target", "") or "").strip().lower() not in skip
        })
        if len(vals) == 1:
            return vals[0]
        if len(vals) > 1:
            return None          # the reading itself disagrees: nothing to prefer
    meta = ir.metadata if isinstance(ir.metadata, dict) else {}
    try:
        sheet = float(meta.get("sheet_thickness_mm") or 0)
    except (TypeError, ValueError):
        sheet = 0.0
    return sheet if sheet > 0 else None


def _thickness_is_proposed(ir: SketchIR, profile: str, value: float) -> bool:
    """Whether every dimension that says ``value`` is this part's thickness is a proposal."""
    sources = [
        str(getattr(d, "source", "") or "") for d in ir.dimensions
        if _is_thickness_dim(d)
        and str(getattr(d, "target", "") or "").strip().lower() in (f"{profile}.t".lower(), "thickness", "t")
        and abs(float(d.value or 0) - value) <= 1e-6
    ]
    return bool(sources) and all(s in _PROPOSED_THICKNESS_SOURCES for s in sources)


def materialize_dimensions(
    data: dict[str, Any], *, view_scorer: ViewScorer | None = None
) -> dict[str, Any]:
    """Write labeled dimension overrides back into entity/feature/op fields.

    ``resolve()`` applies dims only in-memory for emit. The stored job IR often
    still carries underfit sizes (e.g. outer_circle Ø2 while d1=100), so Review
    forms and holes_off_plate gates see the wrong numbers. Call this before
    persisting IR after extract / operator PATCH.

    This is the COMMIT point — what it writes is what the job carries — so it is where
    the drawing's ink gets to arbitrate (``view_scorer``) before an edge is persisted.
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
        _apply_dimensions(working, view_scorer)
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


def resolve(ir: SketchIR, *, view_scorer: ViewScorer | None = None) -> ResolvedModel:
    """Build a resolved numeric model from validated SketchIR.

    ``view_scorer`` (§6 / §10) lets the drawing's ink arbitrate where the dimension
    rule is guessing. ``None`` — the default, and what every emitter passes — keeps this
    exactly as deterministic as it was.
    """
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
    _apply_dimensions(working, view_scorer)

    model = ResolvedModel(units=working.units.value)
    model.side_cuts = list(working.side_cuts)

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
        elif isinstance(ent, PathEntity):
            model.paths.append(
                # The chord for an arc that describes no circle: the verifier has already
                # flagged it (`path_geometry_invalid`, hard), and a model that cannot be
                # resolved is a job that cannot be emitted, reviewed or corrected.
                ResolvedPath(id=ent.id, points=path_points(ent, on_impossible="chord"),
                             closed=bool(ent.closed))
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
        mode = str(getattr(op, "op", "add") or "add")
        model.ops.append(
            ResolvedOp(
                kind=op.kind,
                profile=op.profile,
                mode=mode,
                height=float(getattr(op, "height", 0) or 0) or None,
                angle=float(getattr(op, "angle", 0) or 0) or None,
                top_profile=getattr(op, "top_profile", None),
                thickness=float(getattr(op, "thickness", 0) or 0) or None,
            )
        )
        # The BASE solid — the one everything else adds to or cuts from.
        #
        # BEHAVIOUR CHANGE, and a deliberate one. Before v2 this assigned on every
        # pass, so with two extrudes the LAST one silently became the part. That was
        # not a decision; it was what a loop with no condition does, and it was
        # invisible because v1 documents carry one op. §4.3 makes the list ORDERED,
        # and in an ordered feature tree the first op is the stock and the rest are
        # operations on it — last-wins would build the part out of its own boss.
        #
        # For every single-op document, first and last are the same op, so nothing
        # that exists today changes. The emit goldens are the evidence.
        if mode == "cut":
            continue
        if op.kind == "extrude" and model.extrude_profile is None:
            model.extrude_profile = op.profile
            model.extrude_height = float(op.height)
        elif op.kind == "revolve" and model.revolve_profile is None:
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
    if model.polygons or model.paths or model.revolve_profile:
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
