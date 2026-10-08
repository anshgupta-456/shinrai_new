"""Dimension tolerance report — requested labels vs resolved geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from typing import Any

from factory_kernel.ir import CircleEntity, HoleFeature, RectEntity, SketchIR
from factory_kernel.resolve import ResolvedModel, resolve

TOL_MM = 0.05  # absolute tolerance for mm-scale sketches


#: EVERY property a dotted dimension target may name -- the whole vocabulary
#: `_resolved_value` below knows, written down so the other reader of it cannot drift.
#:
#: A dotted target OUTSIDE this set does not disagree with the model; it names something
#: the model has no concept of, and no model will ever satisfy it. MEASURED 2026-09-12 on
#: an 80 x 80 flange: the vision lane read the hole pattern's spans correctly and bound
#: them to invented properties of the outline -- `outline.w_inner` 62, `outline.h_inner`
#: 60.1, `outline.w_inner_top` 60.1, `outline.h_inner_bottom` 40 (they are the M8 and M5
#: centre-to-centre distances, not edges of the plate). All four resolved to None and were
#: counted as a hard `dimension_mismatch`, sending the operator to check four numbers that
#: were right about something else.
#:
#: Same answer as `corner_radius`, `ambiguous_hole_linear` and `pcd_datum`: the number is
#: real, nothing in the solid measures it, so it is CARRIED and visible, never a gate.
KNOWN_DOTTED_PROPS = frozenset({
    "t", "w", "h", "x", "y", "corner.x", "corner.y",
    "center.x", "center.y", "cx", "cy", "d", "dia", "diameter",
})


def _resolved_value(resolved: ResolvedModel, target: str, dim_type: str) -> float | None:
    if "." in target:
        eid, prop = target.split(".", 1)
        if prop == "t":
            return resolved.extrude_height
        for r in resolved.rects:
            if r.id == eid:
                if prop == "w":
                    return r.width
                if prop == "h":
                    return r.height
                if prop == "t":
                    return resolved.extrude_height
        # `inner.w` / `inner.h` / `inner.x` / `inner.y` -- a rectangular cutout's own
        # edges and corner. The resolver applies them; without this they came back
        # `unresolved` and were counted as hard mismatches (2026-09-11).
        if prop in ("w", "h"):
            # A PATH or POLYGON outline measures its span like anything else. Only rects
            # could answer, so `outline.w` on a fitted profile came back unresolved and
            # counted as a hard mismatch -- on the flange, the moment its rebuilt outline
            # kept the R5 corners and therefore stopped being a rect (2026-09-12).
            for shape in (*resolved.paths, *resolved.polygons):
                if shape.id != eid:
                    continue
                pts = list(getattr(shape, "points", []) or [])
                if len(pts) < 3:
                    continue
                vals = [float(p[0] if prop == "w" else p[1]) for p in pts]
                return max(vals) - min(vals)
        for c in resolved.cutouts:
            if c.id == eid:
                if prop == "w":
                    return c.width
                if prop == "h":
                    return c.height
                if prop in ("x", "corner.x"):
                    return c.x
                if prop in ("y", "corner.y"):
                    return c.y
        # `hN.center.x` / `hN.center.y` — the hole-position callouts the vision lane
        # binds. Found on the first HEAD re-score (2026-09-04): once the resolver put
        # the right plate on complex_drawing_1, the job STILL fell to
        # `dimension_mismatch: 10 dimension(s)` — its ten hole-centre callouts, every
        # one equal to its hole, each returning None here and counted as a hard
        # mismatch. A drawing that dimensions its holes was NO-CAD by construction.
        if prop in ("center.x", "center.y", "cx", "cy", "x", "y"):
            for h in resolved.holes:
                if h.id == eid:
                    return h.cx if prop in ("center.x", "cx", "x") else h.cy
        # `hN.dia` -- the dotted spelling of a hole's (or circle's) diameter. The
        # resolver applies it; without this it still reported as unresolved and the job
        # carried a hard `dimension_mismatch` for a number that matched (KS-225,
        # 2026-09-11). A radius callout is compared against the diameter it implies.
        if prop in ("d", "dia", "diameter"):
            scale = 0.5 if dim_type == "radius" else 1.0
            for h in resolved.holes:
                if h.id == eid:
                    return h.diameter * scale
            for c in resolved.circles:
                if c.id == eid:
                    return c.diameter * scale
        return None
    t = target.lower()
    if "thickness" in t or t in ("t", "depth", "extrude", "height") or t.endswith(".t"):
        return resolved.extrude_height
    for h in resolved.holes:
        if h.id == target and dim_type in ("diameter", "linear", "radius"):
            return h.diameter
    for c in resolved.circles:
        if c.id == target:
            return c.diameter
    for r in resolved.rects:
        if r.id == target:
            return r.width
    if target == resolved.extrude_profile and dim_type == "linear":
        return resolved.extrude_height
    return None


def _path_arc_radius(ir: SketchIR, target: str) -> float | None:
    """The radius of the arcs on the path ``target`` names, when they agree.

    A radius callout against an outline -- `R4.5 -> outline` -- had nowhere to resolve:
    the resolved model flattens a path to points, so the radius that IS in the shape was
    reported `unresolved` and counted as a hard `dimension_mismatch`. MEASURED
    2026-09-13 on 596-260702-3147-BIN, whose `R4.5` matched its own outline exactly.

    Only when every arc agrees. A profile with two different radii has no single answer
    to "is R4.5 satisfied", and inventing one would hide the disagreement.
    """
    eid = target.strip().lower()
    if not eid or "." in eid:
        return None
    for ent in ir.entities:
        if type(ent).__name__ != "PathEntity" or str(getattr(ent, "id", "")).lower() != eid:
            continue
        radii = [
            float(getattr(seg, "radius", 0.0) or 0.0)
            for seg in ent.segments
            if type(seg).__name__ == "ArcSegment"
        ]
        radii = [r for r in radii if r > 0]
        if not radii or max(radii) - min(radii) > TOL_MM:
            return None
        return sum(radii) / len(radii)
    return None


_NAMED_AXIS = {"w": "w", "width": "w", "h": "h", "height": "h"}


def _named_axis_target(dim: Any, resolved: ResolvedModel) -> str | None:
    """`{"id": "w", "target": "outline"}` is the outline's WIDTH, written without the dot.

    MEASURED 2026-09-25 on 432-260624-3030-HX: the vision model stated the part's width as
    `w = 90` on the bare `outline` and traced an outline 45 wide. The bare target resolved
    to the extrude height, and the extrude row -- also `outline`, and matching -- made the
    90-against-45 row a "conflicting label", so nothing was reported and the job went
    `quote_ready` without its Ø25 hole. Only a linear on a bare OUTLINE id (rect, path,
    polygon) whose own id names the axis.
    """
    target = str(getattr(dim, "target", "") or "")
    if str(getattr(dim, "type", "") or "") != "linear" or not target or "." in target or "," in target:
        return None
    axis = _NAMED_AXIS.get(str(getattr(dim, "id", "") or "").lower().rsplit("_", 1)[-1])
    if not axis:
        return None
    outlines = {r.id for r in resolved.rects} | {
        s.id for s in (*resolved.paths, *resolved.polygons)}
    return f"{target}.{axis}" if target in outlines else None


def build_tolerance_report(ir: SketchIR) -> list[dict[str, Any]]:
    """Return per-dimension requested vs resolved rows for operator TRUST."""
    resolved = resolve(ir)
    rows: list[dict[str, Any]] = []
    degraded = False
    if ir.metadata and isinstance(ir.metadata, dict):
        degraded = bool(ir.metadata.get("vision_degraded"))

    for dim in ir.dimensions:
        named = _named_axis_target(dim, resolved)
        if named:
            dim = dim.model_copy(update={"target": named})
        dim_type = str(getattr(dim, "type", "") or "")
        # Angular / semantic dims are review carriers — not hard geometry gates.
        if dim_type == "dimension":
            rows.append(
                {
                    "id": dim.id,
                    "type": dim_type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": True,
                    "note": "non_geometry",
                }
            )
            continue
        # A dotted target naming a property this kernel has no concept of (see
        # KNOWN_DOTTED_PROPS) is an unbound reading, not a mismatch.
        _prop = str(dim.target or "").partition(".")[2]
        if _prop and _prop not in KNOWN_DOTTED_PROPS:
            rows.append(
                {
                    "id": dim.id,
                    "type": dim.type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": True,
                    "matched": None,
                    "note": "unbindable_target",
                }
            )
            continue
        actual = _resolved_value(resolved, dim.target, dim.type)
        if actual is None and dim_type == "radius":
            actual = _path_arc_radius(ir, str(dim.target or ""))
        # A pitch-circle diameter is a datum for a hole pattern, not an edge of the
        # model: nothing in the solid measures it, so it is carried and never gated
        # (2026-09-12 -- it was compared with the centre hole it had been bound to).
        from factory_kernel.resolve import PCD_DATUM_ID

        if PCD_DATUM_ID.search(str(dim.id or "")):
            rows.append(
                {
                    "id": dim.id,
                    "type": dim.type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": True,
                    "matched": None,
                    "note": "pcd_datum",
                }
            )
            continue
        # A RADIUS on a rectangle is its corner radius. Comparing it with the width --
        # which is what the un-dotted rect lookup returns -- reported `R6` on a 150 mm
        # plate as "6 does not match 150" (4117-NGN, 2026-09-11). It is carried as an
        # advisory row: the number is real, and no edge of the model measures it.
        if (str(dim.type or "") == "radius" and "." not in str(dim.target or "")
                and any(r.id == dim.target for r in resolved.rects)):
            rows.append(
                {
                    "id": dim.id,
                    "type": dim.type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": True,
                    "matched": None,
                    "note": "corner_radius",
                }
            )
            continue
        # A bare `linear` on a hole id asserts nothing checkable: the number may be the
        # hole's x, its y, its pitch or its bore, and the lane that wrote it did not say.
        # Comparing it against the diameter and calling the difference a mismatch sent
        # the operator to check a bore that was right (RK01-00-002, 2026-09-11: 38 and
        # 65 -- a coordinate and a pitch -- "mismatched" a Ø6). Such a row is carried as
        # advisory: visible, never a gate.
        if (str(dim.type or "") == "linear" and "." not in str(dim.target or "")
                and any(h.id == dim.target for h in resolved.holes)):
            hole_d = next(h.diameter for h in resolved.holes if h.id == dim.target)
            if abs(float(hole_d) - float(dim.value)) > TOL_MM:
                rows.append(
                    {
                        "id": dim.id,
                        "type": dim.type,
                        "target": dim.target,
                        "requested": dim.value,
                        "resolved": None,
                        "delta": None,
                        "ok": True,
                        "matched": None,
                        "note": "ambiguous_hole_linear",
                    }
                )
                continue
        if actual is None:
            rows.append(
                {
                    "id": dim.id,
                    "type": dim.type,
                    "target": dim.target,
                    "requested": dim.value,
                    "resolved": None,
                    "delta": None,
                    "ok": False,
                    "note": "vision_degraded" if degraded else "unresolved",
                }
            )
            continue
        delta = abs(actual - dim.value)
        # Thickness labels often conflict (0.25 vs 0.5 vs preview height) — allow
        # a looser relative band so they don't drown real Ø / edge mismatches.
        target_l = str(dim.target or "").lower()
        is_thickness = (
            "thickness" in target_l
            or target_l in ("t", "depth", "extrude")
            or target_l.endswith(".t")
        )
        tol = max(TOL_MM, abs(dim.value) * 0.35) if is_thickness else TOL_MM
        matched = delta <= tol
        # `ok` stays false on a degraded run so the operator's table shows no green
        # ticks for geometry nothing verified. `matched` records the separate, factual
        # question -- did the requested number and the resolved one agree -- because
        # the verifier turns this row into the claim "N dimensions do not match", and
        # on RK01-00-002 it made that claim about 38 == 38 and 80 == 80 (2026-09-11).
        # A reader who is told a number disagrees goes looking for a disagreement.
        ok = (not degraded) and matched
        rows.append(
            {
                "id": dim.id,
                "type": dim.type,
                "target": dim.target,
                "requested": dim.value,
                "resolved": actual,
                "delta": delta,
                "ok": ok,
                "matched": matched,
                "note": "vision_degraded" if degraded else ("match" if ok else "mismatch"),
            }
        )

    if resolved.extrude_height is not None:
        rows.append(
            {
                "id": "extrude_height",
                "type": "linear",
                "target": resolved.extrude_profile or "extrude",
                "requested": resolved.extrude_height,
                "resolved": resolved.extrude_height,
                "delta": 0.0,
                "ok": not degraded,
                "note": "vision_degraded" if degraded else "extrude",
            }
        )

    return rows
