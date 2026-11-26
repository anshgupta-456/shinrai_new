"""Turn a flat plate into the formed part the sheet describes -- deterministically, for any flanges.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A sheet-metal part drawn as a flat plan view plus a side view of its bent flanges reads, to
every lane that works from the plate rectangle, as a FLAT PLATE -- each flange is a number in
another view. Observed on a customer sheet (a plate with a flange along one edge): the part came
back flat with `bend_geometry` raised.

This module used to build exactly one shape: one 90° flange, i.e. an L, and it threw away every
hole the plate had ("the flat plate's features sit in ITS frame"). A channel, a Z, a flange bent
the other way or at another angle had no way in, and a bracket came out blank.

WHAT THIS DOES. Given the flat plate (one rectangle, one extrude at the gauge) and the facts about
its flanges -- which EDGE of the plan view each runs along, how tall it is, which way it is bent and
by how much -- it builds the formed section with `sheet_form` (one flange is an L, two flanges on
opposite edges bent the same way a channel, bent opposite ways a Z, at any angle) and carries the
plan's holes and windows onto the web, where the plan view shows them. It never reads anything off
a drawing: the facts come from the caller and are validated here against the plate they describe.
A flange that cannot fit, or is thinner than the sheet can form, is refused and the flat plate
stays. A hole that would sit in a bend is not invented somewhere else: it is counted and the
operator is told.

THE FRAME is `sheet_form`'s: the section lies in XY, the part's length along Z. For flanges on the
plan's horizontal edges the web spans the plan's y (from its bottom edge) and the length is its x;
for flanges on the vertical edges the web spans x (from the left edge) and the length runs down y
from the top edge -- both proper rotations of the plan, so a part is never built as its mirror image.
"""
from __future__ import annotations

from typing import Any, Sequence

from factory_kernel import sheet_form

#: A flange shorter than this many sheet thicknesses cannot be formed (the die needs a land).
MIN_FLANGE_OVER_T = sheet_form.MIN_FLANGE_OVER_T
#: A flange longer than this share of the web is not a flange of that web: it is the web.
MAX_FLANGE_OVER_WEB = 0.8

#: Where the facts came from, for the operator's note.
SOURCE_KEY = "bend_read_by_model"

#: The plan view's four edges, as (axis the flange runs along, which end of the web it sits on).
EDGES = {
    "bottom": ("horizontal", "lo"),
    "top": ("horizontal", "hi"),
    "left": ("vertical", "lo"),
    "right": ("vertical", "hi"),
}


def _single_flat_plate(ir: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``(rect, extrude op)`` when the IR is exactly one flat plate, else ``None``."""
    ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    rects = [e for e in ents if e.get("kind") == "rect"]
    if len(rects) != 1 or len(ents) != 1:
        return None
    if any(o.get("kind") in ("sheet_bend", "revolve", "loft", "sheet_tray") for o in ops):
        return None
    adds = [o for o in ops if o.get("kind") == "extrude" and str(o.get("op") or "add").lower() == "add"]
    if len(adds) != 1:
        return None
    return rects[0], adds[0]


def is_flat_plate(ir: dict[str, Any]) -> bool:
    """Whether ``ir`` is the shape this module can form."""
    return _single_flat_plate(ir) is not None


def _clean_flanges(flanges: Sequence[dict[str, Any]]) -> list[dict[str, Any]] | None:
    out: list[dict[str, Any]] = []
    for f in flanges or []:
        if not isinstance(f, dict):
            return None
        edge = str(f.get("edge") or "")
        if edge not in EDGES:
            return None
        try:
            height = float(f.get("height"))
            angle = float(f.get("angle_deg") if f.get("angle_deg") is not None else 90.0)
        except (TypeError, ValueError):
            return None
        side = str(f.get("side") or "up")
        if side not in ("up", "down"):
            return None
        if not (0.0 < angle <= sheet_form.MAX_TURN_DEG):
            return None
        out.append({"edge": edge, "height": height, "angle_deg": angle, "side": side})
    if not out or len(out) > 2 or len({f["edge"] for f in out}) != len(out):
        return None
    if len({EDGES[f["edge"]][0] for f in out}) != 1:
        return None          # flanges on two ADJACENT edges bend along crossing lines: not one section
    return out


def form_flat_plate(
    flat_ir: dict[str, Any],
    flanges: Sequence[dict[str, Any]],
    *,
    inner_radius: float | None = None,
    source: str = "bend_from_look",
) -> dict[str, Any] | None:
    """The formed IR for ``flat_ir`` with ``flanges`` bent up from its edges, or ``None``.

    Each flange is ``{"edge": bottom|top|left|right, "height": mm (outside), "angle_deg": bend
    from flat (90 = square), "side": "up"|"down"}`` -- "up" toward the viewer of the plan view.
    One or two flanges, on edges that are parallel. ``None`` -- leaving the flat plate alone --
    unless every number is plausible for THIS plate.
    """
    found = _single_flat_plate(flat_ir)
    clean = _clean_flanges(flanges)
    if found is None or clean is None:
        return None
    rect, extrude = found
    try:
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
        t = float(extrude.get("height") or 0)
        x0, y0 = (float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2])
    except (TypeError, ValueError):
        return None
    if min(w, h, t) <= 0:
        return None
    axis = EDGES[clean[0]["edge"]][0]
    web, length = (h, w) if axis == "horizontal" else (w, h)
    for f in clean:
        if f["height"] < MIN_FLANGE_OVER_T * t or f["height"] > MAX_FLANGE_OVER_WEB * web:
            return None
    lo = next((f for f in clean if EDGES[f["edge"]][1] == "lo"), None)
    hi = next((f for f in clean if EDGES[f["edge"]][1] == "hi"), None)
    legs: list[float] = []
    turns: list[float] = []
    start = 0.0

    def signed(f: dict[str, Any]) -> float:
        return f["angle_deg"] if f["side"] == "up" else -f["angle_deg"]

    if lo is not None:
        legs.append(lo["height"])
        turns.append(signed(lo))
        start = -signed(lo)
    legs.append(web)
    if hi is not None:
        legs.append(hi["height"])
        turns.append(signed(hi))
    radius = float(inner_radius) if inner_radius and inner_radius > 0 else t
    sec = sheet_form.make_section(legs, turns, t, radius, start)
    if sec is None:
        return None
    web_frame = sheet_form.leg_frames(sec)[1 if lo is not None else 0]

    def plan_to_section(px: float, py: float) -> tuple[float, float]:
        if axis == "horizontal":
            return py - y0, px - x0
        return px - x0, (y0 + h) - py

    # THE PLAN'S HOLES AND WINDOWS ARE ON THE WEB. The plan view is the web seen face-on, so
    # every hole it shows goes through the web at the same place; only one that would cut a
    # bend has nowhere true to go.
    cuts: list[dict[str, Any]] = []
    carried: set[str] = set()
    dropped = 0
    in_bend = 0
    for f in flat_ir.get("features") or []:
        if not isinstance(f, dict):
            continue
        kind = f.get("kind")
        try:
            if kind == "hole":
                cx, cy = (float(v) for v in f.get("center")[:2])
                d = float(f.get("diameter"))
                u, z = plan_to_section(cx, cy)
                half_u = half_z = d / 2.0
                size = None
            elif kind == "rect_cutout":
                cx0, cy0 = (float(v) for v in (f.get("corner") or [0.0, 0.0])[:2])
                fw, fh = float(f.get("width")), float(f.get("height"))
                u, z = plan_to_section(cx0 + fw / 2.0, cy0 + fh / 2.0)
                size = (fh, fw) if axis == "horizontal" else (fw, fh)
                half_u, half_z = size[0] / 2.0, size[1] / 2.0
                d = None
            else:
                dropped += 1
                continue
        except (TypeError, ValueError, IndexError):
            dropped += 1
            continue
        if not (half_z - 1e-6 <= z <= length - half_z + 1e-6) or not (0.0 <= u <= web):
            dropped += 1
            continue
        if u - half_u < web_frame.flat_start - 1e-6 or u + half_u > web_frame.flat_end + 1e-6:
            dropped += 1
            in_bend += 1
            continue
        src = str(f.get("position_source") or "read")
        cuts.append(sheet_form.leg_cut(
            web_frame, t, a=u, z=z, diameter=d, size=size,
            cut_id=str(f.get("id") or f"cut{len(cuts) + 1}"), source=f"plan:{src}",
        ))
        if f.get("id"):
            carried.add(str(f.get("id")))

    # WHAT THE FORMED PART DOES NOT CARRY. The plate's own extents and gauge are rebuilt; a
    # dimension of a hole that went onto the web is carried by that hole's cut; every other
    # dimension the reader attached (a corner radius, an offset) has nowhere to land, and is
    # counted so the operator is told how much of the sheet this model leaves out.
    plate_id = str(rect.get("id") or "")
    dropped_dims = 0
    for dim in flat_ir.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        root, _, prop = str(dim.get("target") or "").partition(".")
        if root == plate_id and prop.lower() in ("w", "h", "t", "width", "height", "thickness"):
            continue
        if root in carried:
            continue
        dropped_dims += 1

    record: dict[str, Any] = {
        "flange": clean[0]["height"],
        "angle_deg": clean[0]["angle_deg"],
        "flanges": [dict(f) for f in clean],
        "section": sheet_form.describe(sec),
        # The plan view this part was formed from (its outside extents, as the sheet draws it),
        # so a measurement of "is the 300 x 200 plate still there" can find it after forming.
        "plan_mm": [w, h],
    }
    if len(clean) == 1:
        record["runs_along"] = f"{axis}_edge"
    if cuts:
        record["holes_carried"] = len(cuts)
    if in_bend:
        record["features_in_bend_zone"] = in_bend
    if dropped_dims:
        record["dimensions_not_carried"] = dropped_dims
    meta: dict[str, Any] = {"pipeline_a": True, "source": source, SOURCE_KEY: record}
    sources = {"leg_a": "ocr_callout", "thickness": "ocr_callout", "width": "ocr_callout"}
    sources.update({name: "vlm" for name in ("leg_b", "leg_c", "leg_d")})
    out = sheet_form.formed_ir(
        sec, length, side_cuts=cuts, base=flat_ir, metadata=meta, dimension_sources=sources,
    )
    if dropped:
        out["metadata"]["bend_repair_dropped_features"] = (
            int((flat_ir.get("metadata") or {}).get("bend_repair_dropped_features") or 0) + dropped
        )
    return out


#: A bar drawn by its cross-section is long against that section; one barely longer than its
#: section is a bracket, and a bracket is drawn with a plan view (`form_flat_plate`).
BAR_MIN_LENGTH_OVER_SECTION = 3.0
#: Longer than any sheet a press brake in this trade bends.
MAX_BAR_LENGTH_MM = 12000.0

#: Where a bar's facts came from, for the operator's note.
SECTION_SOURCE_KEY = "section_read_by_model"


def is_already_formed(ir: dict[str, Any]) -> bool:
    """A forming record, or a section run along a length well beyond its own size."""
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    if any(o.get("kind") in ("sheet_bend", "sheet_tray", "loft", "revolve") for o in ops):
        return True
    sizes: dict[str, float] = {}
    for e in ir.get("entities") or []:
        if not isinstance(e, dict) or e.get("kind") != "polygon":
            continue
        pts = [p for p in (e.get("points") or []) if isinstance(p, (list, tuple)) and len(p) >= 2]
        if len(pts) >= 3:
            xs, ys = [float(p[0]) for p in pts], [float(p[1]) for p in pts]
            sizes[str(e.get("id"))] = max(max(xs) - min(xs), max(ys) - min(ys))
    for o in ops:
        if o.get("kind") == "extrude" and str(o.get("profile")) in sizes:
            try:
                if float(o.get("height") or 0) > BAR_MIN_LENGTH_OVER_SECTION * sizes[str(o.get("profile"))]:
                    return True
            except (TypeError, ValueError):
                continue
    return False


def _bar_hole_placements(
    sec: "sheet_form.Section", holes: dict[str, Any], length: float,
) -> list[tuple[int, float, float, float]] | str:
    """``[(leg, a, z, diameter)]`` for every hole of a bar reading, or why none can be placed.

    Two readings are accepted. One leg (`vision.bend_look.clean_bar_holes`): ``leg``, ``a`` across
    it, ``z`` along the bar. Rows read off a SIDE view (`vision.bar_face`): ``rows`` of
    ``{"from_top", "z"}``, each row's height measured down from the top of the face view, which is
    the top of the section. A side view looks across the vertical legs, so a row is drilled through
    the one vertical leg whose flat band holds its whole diameter at that height; a row no vertical
    leg holds, or two could, is a reading the section does not explain. All or none: one hole that
    would cut a bend or leave the bar means the reading is wrong somewhere.
    """
    frames = sheet_form.leg_frames(sec)
    try:
        d = float(holes["diameter"])
    except (KeyError, TypeError, ValueError):
        return "the hole reading has no diameter"
    if d <= 0:
        return "the hole reading has no diameter"
    out: list[tuple[int, float, float, float]] = []
    if holes.get("rows") is not None:
        top = max(p[1] for p in sheet_form.outline(sec))
        try:
            rows = [(float(r["from_top"]), [float(z) for z in r["z"]]) for r in holes["rows"]]
        except (KeyError, TypeError, ValueError):
            return "the hole rows are unreadable"
        if not rows:
            return "the hole rows are unreadable"
        for from_top, zs in rows:
            y = top - from_top
            hits = []
            for f in frames:
                if abs(f.direction[0]) > 1e-9:
                    continue                              # not a vertical leg: a side view sees its edge
                a = (y - f.origin[1]) / f.direction[1]
                if f.flat_start - 1e-6 <= a - d / 2 and a + d / 2 <= f.flat_end + 1e-6:
                    hits.append((f.index, a))
            if len(hits) != 1:
                return (f"no vertical leg holds a row {from_top:g} mm from the top" if not hits else
                        f"two legs could hold the row {from_top:g} mm from the top")
            leg_i, a = hits[0]
            out.extend((leg_i, round(a, 3), z, d) for z in zs)
    else:
        try:
            leg_i = int(holes["leg"])
            a = float(holes["a"])
            frame = frames[leg_i]
            zs = [float(z) for z in holes["z"]]
        except (KeyError, TypeError, ValueError, IndexError):
            return "the hole reading names no leg of this section"
        if not (frame.flat_start - 1e-6 <= a - d / 2 and a + d / 2 <= frame.flat_end + 1e-6):
            return "a hole would cut a bend or leave the leg"
        out = [(leg_i, a, z, d) for z in zs]
    if not out or not all(d / 2 - 1e-6 <= z <= length - d / 2 + 1e-6 for _, _, z, _ in out):
        return "a hole would cut a bend or leave the leg"
    return out


def form_bar_from_section(
    ir_dict: dict[str, Any],
    facts: dict[str, Any],
    *,
    holes: dict[str, Any] | None = None,
    inner_radius: float | None = None,
    source: str = "section_from_look",
) -> dict[str, Any] | None:
    """A bar drawn by its cross-section, built as that section run along its length -- or ``None``.

    ``facts`` is `vision.bend_look.clean_section`'s answer: ``legs`` (outside extents, walking the
    section), ``turns_deg`` and ``start_deg`` (from the directions the legs run on the page),
    ``thickness`` and ``length``. MEASURED 2026-11-24 on KS-452 page 3: the page draws a 70 x 66.5 L
    and ``ℓ=2582``, and the reader built the L's OUTLINE as a flat plate 3.2 thick. Whatever the
    reader made of the page is replaced: what it read was the section, not the part.
    """
    try:
        legs = [float(v) for v in facts["legs"]]
        turns = [float(v) for v in facts["turns_deg"]]
        t = float(facts["thickness"])
        length = float(facts["length"])
        start = float(facts.get("start_deg") or 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    if not legs or not (0 < length <= MAX_BAR_LENGTH_MM):
        return None
    if length < BAR_MIN_LENGTH_OVER_SECTION * max(legs):
        return None
    sec = None
    for r in ((float(inner_radius) if inner_radius and inner_radius > 0 else t), 0.0):
        sec = sheet_form.make_section(legs, turns, t, r, start)
        if sec is not None:
            break
    if sec is None:
        return None
    replaced = sum(1 for e in ir_dict.get("entities") or [] if isinstance(e, dict))
    dropped = sum(1 for f in ir_dict.get("features") or [] if isinstance(f, dict))
    record = {
        "legs": legs, "turns_deg": turns, "thickness": t, "length": length,
        "length_from": facts.get("length_from"), "looks_like": facts.get("looks_like"),
        "replaced_entities": replaced,
    }
    # How the legs were settled: as the model read them, from the section's two dimensioned faces,
    # or read twice and NOT settled (built anyway, and the operator is told).
    if facts.get("legs_from"):
        record["legs_from"] = facts["legs_from"]
    if facts.get("legs_doubtful"):
        record["legs_doubtful"] = True
    if dropped:
        record["features_not_carried"] = dropped
    # THE HOLES ALONG IT, all or none. `holes` is `vision.bend_look.clean_bar_holes`'s answer: one leg,
    # one distance across it, the centres along the bar. Every hole must sit where both faces of that
    # leg are flat and inside the bar's length; one that would cut a bend or leave the leg means the
    # reading is wrong somewhere, so none is placed and the record says why.
    cuts: list[dict[str, Any]] = []
    if holes:
        placed = _bar_hole_placements(sec, holes, length)
        if isinstance(placed, str):
            record["holes_refused"] = placed
        else:
            frames = sheet_form.leg_frames(sec)
            source = "face_view_pixels" if holes.get("rows") is not None else "vlm_section"
            cuts = [sheet_form.leg_cut(frames[leg_i], t, a=a, z=z, diameter=d, cut_id=f"bar_h{i + 1}",
                                       source=source) for i, (leg_i, a, z, d) in enumerate(placed)]
            record["holes_placed"] = len(cuts)
            record["holes_chain_from"] = holes.get("chain_from")
            if holes.get("rows") is not None:
                record["holes_rows"] = len(holes["rows"])
                record["holes_from"] = "face_view_pixels"
                if holes.get("model_count") is not None:
                    record["holes_model_count"] = holes["model_count"]
    sources = {name: "vlm" for name in ("leg_a", "leg_b", "leg_c", "leg_d", "leg_e", "leg_f", "width")}
    sources["thickness"] = "vlm"
    return sheet_form.formed_ir(
        sec, length, base=ir_dict, dimension_sources=sources, side_cuts=cuts,
        metadata={"pipeline_a": True, "source": source, SECTION_SOURCE_KEY: record},
    )


def build_flange_bend_ir(
    flat_ir: dict[str, Any],
    *,
    flange_height: float,
    runs_along: str,
    angle_deg: float = 90.0,
    inner_radius: float | None = None,
) -> dict[str, Any] | None:
    """The one-flange form of `form_flat_plate`, in the older vocabulary.

    ``runs_along`` is ``"horizontal_edge"`` (the flange runs along the plan's x edge, taken as its
    bottom edge) or ``"vertical_edge"`` (its left edge), bent up.
    """
    edge = {"horizontal_edge": "bottom", "vertical_edge": "left"}.get(runs_along)
    if edge is None:
        return None
    try:
        angle = float(angle_deg)
    except (TypeError, ValueError):
        return None
    if not (0.0 < angle <= 180.0):
        return None
    return form_flat_plate(
        flat_ir, [{"edge": edge, "height": flange_height, "angle_deg": angle, "side": "up"}],
        inner_radius=inner_radius,
    )
