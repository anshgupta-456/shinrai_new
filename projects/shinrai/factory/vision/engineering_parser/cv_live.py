"""Live OpenCV bridge — wire geometry_cv into Pipeline A.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

CV owns topology (outline shape, hole COUNT + relative positions).
OCR owns millimetre numbers. This module joins them on the live path.
Fail-soft: missing OpenCV / empty raster → OCR IR unchanged.
"""
from __future__ import annotations

import copy
import math
import os
import re
from pathlib import Path
from typing import Any

from factory_kernel.hole_pattern import parse_hole_pattern
from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions

from .geometry_cv import STATION_GRADE, CVGeometry, extract_cv_geometry


def _outline_prior(image_path: Path) -> tuple[float, float, float, float] | None:
    """The part's box from the ink/vector outline sidecar beside the page, if written.

    The thick-line face (`ink_faces`) and the vector outline (`vector_pdf`) are read
    for the extent binder and the §6 mask and left beside the page as
    ``<page>.vector-outline.json``; the contour lane never asked. MEASURED 2026-09-12 on
    a quotation form: the union rule joined the form's drawing cell into a 0.97-aspect
    "part" while the sidecar held the 80 x 80 flange at [0.35, 0.46, 0.65, 0.69]. Where
    the ink has already found the face, the contour lane starts from it.
    """
    try:
        from vector_pdf import read_outline_sidecar
    except Exception:  # noqa: BLE001 -- no sidecar module on this path: no prior
        return None
    data = read_outline_sidecar(image_path)
    if not isinstance(data, dict):
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in (data.get("bbox") or []))
    except (TypeError, ValueError):
        return None
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        return None
    return (x0, y0, x1, y1)
from .ir_from_cv import build_cv_ir, corroborates

CV_LIVE = os.environ.get("FACTORY_CV_LIVE", "1").strip().lower() not in ("0", "off", "false")


def _profile_extent_mm(ir: dict[str, Any]) -> tuple[float | None, float | None]:
    """Outer envelope in mm: the LARGEST body on the sketch, whatever kind it is.

    A BORE IS NEVER BIGGER THAN ITS PART. Circles were asked first and answered for the
    whole part, which is right for a disk and wrong for anything with a hole drawn as a
    circle entity: MEASURED 2026-09-12 on an 80 x 80 flange whose Ø12 centre bore is its
    only circle -- the part was taken as 12 x 12 mm, so every CV hole was placed and
    sized against a part 6.7x too small (eight Ø0.7 holes at 1.4..10.8 mm).

    Every kind contributes its own envelope and the largest wins, so a disk still
    answers its OD, a plate its W x H, and a profile the span of the boundary drawn.
    """
    spans: list[tuple[float, float]] = []
    for e in (ir.get("entities") or []):
        if not isinstance(e, dict):
            continue
        kind = str(e.get("kind") or "")
        try:
            if kind == "circle":
                d = float(e.get("diameter") or 0)
                if d > 0:
                    spans.append((d, d))
            elif kind == "rect":
                w, h = float(e.get("width") or 0), float(e.get("height") or 0)
                if w > 0 and h > 0:
                    spans.append((w, h))
            elif kind == "polygon":
                pts = [(float(p[0]), float(p[1])) for p in (e.get("points") or [])]
                if len(pts) >= 3:
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    spans.append((max(xs) - min(xs), max(ys) - min(ys)))
            elif kind == "path":
                pts = [(float(e["start"][0]), float(e["start"][1]))]
                pts += [(float(s["to"][0]), float(s["to"][1])) for s in (e.get("segments") or [])]
                if len(pts) >= 3:
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    spans.append((max(xs) - min(xs), max(ys) - min(ys)))
        except (TypeError, ValueError, KeyError, IndexError):
            continue
    spans = [(w, h) for w, h in spans if w > 0 and h > 0]
    if not spans:
        return None, None
    return max(spans, key=lambda wh: wh[0] * wh[1])


def _hole_diameter_mm(ir: dict[str, Any], ocr_text: str) -> float | None:
    pattern = parse_hole_pattern(ocr_text or "")
    if pattern.diameter and 0.8 <= float(pattern.diameter) <= 50.0:
        return float(pattern.diameter)
    dims = parse_ocr_dimensions(ocr_text or "")
    small = sorted(d.value for d in dims if d.kind == "diameter" and 0.8 <= d.value <= 50.0)
    if small:
        return float(small[0])
    feats = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"]
    bolts = [f for f in feats if not str(f.get("id") or "").startswith("bore")]
    if bolts:
        try:
            return float(bolts[0].get("diameter") or 0) or None
        except (TypeError, ValueError):
            return None
    return None


def _thickness_mm(ir: dict[str, Any], ocr_text: str) -> float | None:
    gauge = harvest_sheet_thickness(ocr_text or "")
    if gauge is not None:
        return float(gauge)
    for op in ir.get("ops") or []:
        if isinstance(op, dict) and op.get("kind") == "extrude":
            try:
                h = float(op.get("height") or 0)
            except (TypeError, ValueError):
                continue
            if 0.2 <= h <= 50.0:
                return h
    return None


def _bolt_features(ir: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        f
        for f in (ir.get("features") or [])
        if isinstance(f, dict)
        and f.get("kind") == "hole"
        and not str(f.get("id") or "").lower().startswith("bore")
    ]


def _degenerate_bolts(ir: dict[str, Any]) -> bool:
    """True when bolt holes are missing or piled at the origin (classic VLM failure)."""
    bolts = _bolt_features(ir)
    if not bolts:
        return True
    centers: list[tuple[float, float]] = []
    for f in bolts:
        c = f.get("center")
        if not (isinstance(c, (list, tuple)) and len(c) >= 2):
            return True
        try:
            centers.append((float(c[0]), float(c[1])))
        except (TypeError, ValueError):
            return True
    if all(abs(x) < 1e-6 and abs(y) < 1e-6 for x, y in centers):
        return True
    if len({(round(x, 3), round(y, 3)) for x, y in centers}) == 1 and len(centers) >= 2:
        return True
    return False


def _needs_cv_holes(ir: dict[str, Any], ocr_text: str = "", *, cv_holes: int = 0) -> bool:
    """True when OCR indicates holes but placement is missing/weak."""
    clarify = ir.get("clarify") or []
    codes = {c.get("code") for c in clarify if isinstance(c, dict)}
    if codes & {"hole_pattern_unresolved", "hole_position", "pcd_inferred"}:
        return True
    # The CV lane, corroborated by the sheet's own stations or printed sizes, sees more
    # holes than the IR holds. The old gate opened only for an `n-φ` callout; a sheet
    # that labels each hole on its own (`Φ8.4` eight times) never opened it, and the
    # part shipped with one hole (4117-NGN, 2026-09-11).
    if cv_holes >= 2 and len(_bolt_features(ir)) + 1 < cv_holes:
        return True
    if _degenerate_bolts(ir):
        pattern = parse_hole_pattern(ocr_text or "")
        if pattern.count >= 2 or "hole_position" in codes:
            return True
        if len(_bolt_features(ir)) >= 2:
            return True
    bolts = _bolt_features(ir)
    if bolts and not _degenerate_bolts(ir):
        return False
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    unresolved = meta.get("hole_pattern_unresolved") or []
    if unresolved:
        return True
    pattern = parse_hole_pattern(ocr_text or "")
    # Only invite CV placement when OCR already claims a multi-hole pattern.
    return bool(pattern.count >= 2 and pattern.diameter)


def disk_outline_present(ir: dict[str, Any] | None) -> bool:
    """Whether the part's OUTLINE is a circle -- the evidence a disk actually needs.

    A hole count is not that evidence: `4-φ11` is printed on rectangular plates as often
    as on flanges. Promoting an UNKNOWN family to `disk` on the count alone let a square
    plate with corner holes receive a bolt circle at 0.8 x its width, labelled read, with
    its placement flags deleted (audit 2026-09-24, E1). The first ADD op's profile
    decides; with no ops, a circle and no rect/polygon/path entity.
    """
    if not isinstance(ir, dict):
        return False
    ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    by_id = {str(e.get("id") or ""): e for e in ents}
    for op in ir.get("ops") or []:
        if not isinstance(op, dict) or str(op.get("op") or "add").lower() != "add":
            continue
        prof = by_id.get(str(op.get("profile") or ""))
        if prof is not None:
            return prof.get("kind") == "circle"
    has_circle = any(e.get("kind") == "circle" for e in ents)
    has_other = any(e.get("kind") in ("rect", "polygon", "path") for e in ents)
    return has_circle and not has_other


def family_for_bolt_repair(family: str | None, ir: dict[str, Any] | None, ocr_text: str) -> str:
    """The family the bolt repair runs under: UNKNOWN becomes `disk` only on a disk outline.

    JA OCR often leaves a real flange's family unknown (verify.py records it), so the
    promotion stays -- but it asks the geometry, not the callout count alone.
    """
    fam = str(family or "unknown")
    if fam in ("unknown", "") and parse_hole_pattern(ocr_text or "").count >= 2             and disk_outline_present(ir):
        return "disk"
    return fam


def repair_disk_bolts_from_ocr(
    ir: dict[str, Any] | None,
    ocr_text: str,
    *,
    part_family: str = "unknown",
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Place flange bolt holes from OCR count/P.C.D when VLM/CV topology is weak."""
    meta: dict[str, Any] = {"ocr_bolt_repair": False}
    if not isinstance(ir, dict):
        return ir, meta
    family = (part_family or "").lower()
    ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict) and e.get("kind") == "circle"]
    looks_disk = family in ("disk", "flange") or disk_outline_present(ir)
    if not looks_disk:
        return ir, meta

    pattern_early = parse_hole_pattern(ocr_text or "")
    bolts = _bolt_features(ir)
    underfit = pattern_early.count >= 2 and len(bolts) + 1 < pattern_early.count

    # Corner-frame bolts on a center-origin disk look "placed" but fail
    # holes_off_plate — treat that as underfit so we rebuild.
    frame_mismatch = False
    if bolts and ents:
        outer = max(ents, key=lambda e: float(e.get("diameter") or 0), default=None)
        if outer is not None:
            try:
                oc = outer.get("center") or [0.0, 0.0]
                ocx, ocy = float(oc[0]), float(oc[1])
                od = float(outer.get("diameter") or 0)
            except (TypeError, ValueError, IndexError):
                ocx = ocy = od = 0.0
            if abs(ocx) < 1e-3 and abs(ocy) < 1e-3 and od > 0:
                r_lim = od / 2.0 + max(1.0, 0.02 * od)
                for b in bolts:
                    try:
                        bx, by = float(b["center"][0]), float(b["center"][1])
                    except (TypeError, ValueError, IndexError, KeyError):
                        continue
                    if (bx * bx + by * by) ** 0.5 > r_lim:
                        frame_mismatch = True
                        break

    if not (_degenerate_bolts(ir) or _needs_cv_holes(ir, ocr_text) or underfit or frame_mismatch):
        return ir, meta

    w_mm, h_mm = _profile_extent_mm(ir)
    if not w_mm or not h_mm:
        dias = sorted(
            {float(e.get("diameter") or 0) for e in ents if float(e.get("diameter") or 0) > 0},
            reverse=True,
        )
        if dias:
            w_mm = h_mm = dias[0]
    if not w_mm or not h_mm:
        return ir, meta

    pattern = parse_hole_pattern(ocr_text or "")
    hole_d = _hole_diameter_mm(ir, ocr_text)
    if pattern.diameter is None and hole_d is not None:
        pattern.diameter = hole_d
    if (
        pattern.count >= 2
        and pattern.pcd is None
        and pattern.rows > 1
        and pattern.cols > 1
        and pattern.pitch_x is None
        and pattern.pitch_y is None
    ):
        pattern.rows = 1
        pattern.cols = pattern.count
    if pattern.pcd is None and pattern.count >= 2:
        rings = sorted(
            {
                float(e.get("diameter") or 0)
                for e in ents
                if 0 < float(e.get("diameter") or 0) < float(w_mm) * 0.95
            },
            reverse=True,
        )
        # Mid concentric rings near the bore are NOT a reliable P.C.D — prefer
        # 0.8×OD unless a ring clearly sits in the bolt-circle band (65–90% OD)
        # and is well clear of the bore/hub.
        bore = min(rings) if rings else 0.0
        band = [
            r
            for r in rings
            if 0.65 * float(w_mm) <= r <= 0.90 * float(w_mm)
            and r >= bore + max(6.0, 0.08 * float(w_mm))
        ]
        if band:
            pattern.pcd = float(max(band))
            meta["ocr_bolt_pcd_source"] = "concentric_ring"
        else:
            pattern.pcd = round(float(w_mm) * 0.8, 3)
            meta["ocr_bolt_pcd_source"] = "0.8od"

    if pattern.count < 2 or pattern.diameter is None or pattern.pcd is None:
        return ir, meta

    from factory_kernel.hole_pattern import solve_hole_centers

    centers, unresolved = solve_hole_centers(pattern, width=float(w_mm), height=float(h_mm))
    if not centers:
        meta["ocr_bolt_unresolved"] = unresolved
        return ir, meta

    # Disk IRs from VLM often put the outer circle at center (0,0) while
    # solve_hole_centers assumes a corner-origin W×H plate. Shift bolts into
    # the entity frame so verify's holes_off_plate sees them on the PCD.
    outer = max(ents, key=lambda e: float(e.get("diameter") or 0), default=None)
    if outer is not None:
        oc = outer.get("center") or [float(w_mm) / 2.0, float(h_mm) / 2.0]
        try:
            ocx, ocy = float(oc[0]), float(oc[1])
        except (TypeError, ValueError, IndexError):
            ocx, ocy = float(w_mm) / 2.0, float(h_mm) / 2.0
        od = float(outer.get("diameter") or 0)
        if (
            abs(ocx) < 1e-3
            and abs(ocy) < 1e-3
            and od > 0
            and abs(od - float(w_mm)) <= max(1.0, 0.05 * float(w_mm))
        ):
            centers = [(x - float(w_mm) / 2.0, y - float(h_mm) / 2.0) for x, y in centers]
            meta["ocr_bolt_frame"] = "center_origin"
        else:
            meta["ocr_bolt_frame"] = "corner_origin"

    out = dict(ir)
    keep = [
        f
        for f in (out.get("features") or [])
        if isinstance(f, dict) and str(f.get("id") or "").lower().startswith("bore")
    ]
    # A P.C.D. this function INFERRED (0.8 x OD, or a ring in the bolt band) places the
    # holes on a circle nobody printed, at an angle nobody printed: count and size are
    # read, places are not -- `callout_layout`, which the standing notes report. They
    # were stamped nothing, which the schema reads as `read`, and the flags that said
    # otherwise were deleted below (audit 2026-09-24, E1).
    pcd_read = "ocr_bolt_pcd_source" not in meta
    # AN EVEN RING IS A READING ONLY WHEN THE SHEET'S ANGLES ALLOW ONE. The pattern
    # expansion already refuses to call an uneven ring read (`pcd_angles_uneven`), and
    # this repair ran after it and laid the same ring out evenly as `read` again --
    # MEASURED 2026-09-25 on 233-260402-9654-NGN, second pass: 9-φ4.5 PCD56 drawn
    # 23° / 45° / 23° apart, still quote_ready. Same test, same answer, both routes.
    from factory_kernel.hole_pattern import _angles_contradict_even_spacing

    uneven = _angles_contradict_even_spacing(ocr_text or "", len(centers))
    if uneven:
        pcd_read = False
        meta["pcd_angles_uneven"] = {"pattern": "ocr_pcd", "count": len(centers), "stated": uneven}
    placed = [
        {
            "kind": "hole",
            "id": f"h{i + 1}",
            "center": [round(float(x), 4), round(float(y), 4)],
            "diameter": round(float(pattern.diameter), 4),
            "source": "ocr_pcd",
            "position_source": "read" if pcd_read else "callout_layout",
        }
        for i, (x, y) in enumerate(centers)
    ]
    out["features"] = keep + placed
    drop = {"hole_pattern_unresolved"}
    if pcd_read:
        drop |= {"hole_position", "pcd_inferred"}
    out["clarify"] = [
        c
        for c in (out.get("clarify") or [])
        if not (isinstance(c, dict) and c.get("code") in drop)
    ]
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["ocr_bolt_repair"] = True
    meta["ocr_bolt_count"] = len(placed)
    meta["ocr_bolt_pcd"] = pattern.pcd
    md.update(meta)
    out["metadata"] = md
    return out, meta


def _stamp_cv_holes(
    ir: dict[str, Any],
    geom: CVGeometry,
    *,
    width_mm: float,
    height_mm: float,
    hole_d: float | None,
) -> dict[str, Any]:
    """Replace/inject bolt-hole features from CV positions × OCR diameter.

    A hole that carries its own measured size (``diameter_mm``, snapped to a printed φ
    when there is one) keeps it -- a sheet with Φ8.4 and Φ3.4 is not eight holes of one
    size. ``hole_d`` is the fallback for holes the page-level pass found unsized."""
    out = dict(ir)
    features = [f for f in (out.get("features") or []) if isinstance(f, dict)]
    keep = [f for f in features if str(f.get("id") or "").lower().startswith("bore")]
    margin = min(width_mm, height_mm) * 0.01
    placed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for i, hole in enumerate(geom.holes):
        cx = hole.u * width_mm
        cy = (1.0 - hole.v) * height_mm
        if not (margin <= cx <= width_mm - margin and margin <= cy <= height_mm - margin):
            continue
        # Skip CV detections that are clearly the center bore (near mid + large).
        if abs(cx - width_mm / 2) < width_mm * 0.08 and abs(cy - height_mm / 2) < height_mm * 0.08:
            if hole.radius_frac >= 0.18:
                continue
        d = hole.diameter_mm if getattr(hole, "diameter_mm", None) else hole_d
        if not d or d <= 0:
            continue
        # A THROUGH-HOLE LIES INSIDE THE PART. A circle that runs off the plate is
        # something else the Hough pass fitted -- a window's corners, a view's arc, the
        # dimension lines around them. MEASURED 2026-09-24 on 143-260302-5738-NGN page 1:
        # the relaxed accumulator returned a Ø117.94 circle centred 55 mm below the top
        # edge of a 408 x 260 panel whose sheet states only φ4.5 and φ22.3; it shipped as a
        # hole and raised `holes_off_plate`. The centre test above admits it; the rim
        # does not.
        r = float(d) / 2.0
        if cx - r < -margin or cx + r > width_mm + margin or cy - r < -margin or cy + r > height_mm + margin:
            rejected.append({"center": [round(cx, 2), round(cy, 2)], "diameter": round(float(d), 2)})
            continue
        feat = {
            "kind": "hole",
            "id": f"h{i + 1}",
            "center": [round(cx, 4), round(cy, 4)],
            "diameter": round(float(d), 4),
            "source": "cv",
        }
        if getattr(hole, "corroborated_by", ""):
            feat["diameter_source"] = "cv_measured" if hole.corroborated_by == "station" else "printed_phi"
        placed.append(feat)
    if rejected:
        md = dict(out.get("metadata") or {})
        md["cv_holes_off_part"] = rejected
        out["metadata"] = md
    if not placed:
        return out
    # A HOLE THE RINGS DID NOT MEASURE IS NOT REPLACED BY THEM. This pass measures rings
    # of about the stated size; a bore at least twice the largest of them is a different
    # feature it never looked for, and replacing "every hole" deleted it. A ring whose
    # centre lies inside such a bore is part of the bore's own circle, not a hole in a
    # hole. MEASURED 2026-09-25 on 250-260625-969-BIN: the model read the plate's central
    # φ34.5 (for a 3/4 socket); CV placed the two φ6 corners plus two "φ6" rings on the
    # bore's rim, dropped the φ34.5, and the job went quote_ready at 1.0.
    #
    # A BORE READ AS A BOSS IS STILL A BORE. The same bore reached here as a `hole` once
    # and as a semantic `boss` with its size in `params` the next time (250-BIN again,
    # 2026-09-25, manual upload), and a rule that only knew `hole` let the rings replace
    # it a second time. `promote_flush_bosses_to_holes` turns the flush ones into holes
    # before this runs; a boss that stands proud is kept here too. ONLY `boss`: a fillet
    # also carries a radius, and a corner R10 read as a "Ø20 bore" would drop a real hole
    # beside it -- 31 stored readings carry one. Countersinks and counterbores are left to
    # the rule they had (their own question).
    from factory_kernel.hole_normalize import feature_round_diameter

    def _round_bore_candidate(f: dict[str, Any]) -> bool:
        if f.get("kind") == "hole":
            return True
        return (f.get("kind") == "feature"
                and str(f.get("feature_type") or "").strip().lower() == "boss")

    largest = max(float(p["diameter"]) for p in placed)
    bores = [
        f for f in features
        if f not in keep and _round_bore_candidate(f)
        and (feature_round_diameter(f) or 0.0) >= 2.0 * largest
        and isinstance(f.get("center"), list) and len(f["center"]) >= 2
    ]
    if bores:
        def _inside(p: dict[str, Any]) -> bool:
            return any(
                math.dist(p["center"][:2], [float(b["center"][0]), float(b["center"][1])])
                < float(feature_round_diameter(b) or 0.0) / 2.0
                for b in bores
            )
        inside = [p for p in placed if _inside(p)]
        placed = [p for p in placed if not _inside(p)]
        keep = keep + bores
        md = dict(out.get("metadata") or {})
        md["cv_kept_larger_holes"] = [str(b.get("id") or "") for b in bores]
        if inside:
            md["cv_rings_inside_bore_dropped"] = [p["center"] for p in inside]
        out["metadata"] = md
    out["features"] = keep + placed
    # Drop stale unresolved-hole clarifies now that CV placed them.
    drop = {"hole_pattern_unresolved", "hole_position", "pcd_inferred"}
    out["clarify"] = [
        c
        for c in (out.get("clarify") or [])
        if not (isinstance(c, dict) and c.get("code") in drop)
    ]
    dims = [d for d in (out.get("dimensions") or []) if isinstance(d, dict)]
    # A DIMENSION BOUND TO A HOLE ID BELONGS TO THAT HOLE. The holes above are new --
    # their ids are re-issued h1..hN -- so anything still targeting an old hole id now
    # names a different hole. MEASURED 2026-09-11 on 4117-NGN: the merge had written
    # `ocr_hole_d: Ø3.4 -> h1` for the single hole it then had; CV placed eight, the
    # Φ8.4 at (95, 180) became the new `h1`, and the resolver applied the 3.4 to it.
    # Such bindings are dropped and recorded, never silently re-pointed.
    replaced = {str(f.get("id") or "") for f in features if f not in keep}
    stale: list[dict[str, Any]] = []
    kept_dims: list[dict[str, Any]] = []
    for d in dims:
        target = str(d.get("target") or "")
        hid = target.split(".", 1)[0] if target else ""
        if hid in replaced:
            stale.append(d)
        else:
            kept_dims.append(d)
    dims = kept_dims
    if stale:
        md = dict(out.get("metadata") or {})
        md["cv_dropped_stale_hole_dims"] = [
            {"id": str(d.get("id") or ""), "target": str(d.get("target") or ""),
             "value": d.get("value")} for d in stale
        ]
        out["metadata"] = md
    # One `d_hole` dimension only when every placed hole is the same size; holes that
    # carry their own sizes are their own statement. AND ONLY WHEN THAT SIZE IS THE ONE
    # THE TEXT STATES: the dimension is the text's size bound to the hole, and `resolve`
    # applies it. MEASURED 2026-09-24 on 143-260302-5738-NGN page 1: once the phantom
    # Ø117.94 was refused, the lone hole left was the ink-measured Ø18.92 (the φ22.3), all
    # placed holes were "one size", and `8-4.5キリ` bound 4.5 to it -- a measured hole
    # shipped four times too small.
    sizes = {round(float(p["diameter"]), 3) for p in placed}
    same_as_stated = bool(hole_d) and len(sizes) == 1 and abs(
        next(iter(sizes)) - float(hole_d)) <= 0.05 * float(hole_d)
    if same_as_stated and not any(d.get("id") == "d_hole" for d in dims):
        dims.append(
            {
                "type": "diameter",
                "id": "d_hole",
                "value": float(hole_d),
                "target": placed[0]["id"],
            }
        )
    out["dimensions"] = dims
    return out


def _mean_axis_deg(angles: list[float]) -> float:
    """The representative direction of a set of UNDIRECTED angles, in degrees.

    An axis has no head or tail, so 179 and 1 describe nearly the same line -- two
    degrees apart. Averaging the numbers gives 90, perpendicular to both. Doubling maps
    the half-circle of axes onto a full circle of directions, where a mean is well
    defined, and halving brings it back.
    """
    if not angles:
        return 0.0
    xs = sum(math.cos(math.radians(2.0 * a)) for a in angles)
    ys = sum(math.sin(math.radians(2.0 * a)) for a in angles)
    if abs(xs) < 1e-12 and abs(ys) < 1e-12:      # exactly opposed: no mean direction
        return float(sorted(angles)[len(angles) // 2])
    return math.degrees(math.atan2(ys, xs)) / 2.0 % 180.0


def _shared_axis(features: list[dict[str, Any]]) -> int:
    """Which coordinate a set of features holds in common: 0 for x, 1 for y.

    Features called out together sit in a row, and a row is the axis their centres vary
    LEAST along. Asked of the arrangement, not of any one feature's orientation.
    """
    xs = [float((f.get("center") or [0, 0])[0]) for f in features]
    ys = [float((f.get("center") or [0, 0])[1]) for f in features]
    if len(xs) < 2:
        return 1
    return 1 if (max(ys) - min(ys)) <= (max(xs) - min(xs)) else 0


def _stated_outline_radius(ir: dict[str, Any], eid: str) -> float | None:
    """The radius the DRAWING states for this outline, from the IR's own dimensions.

    Asked of the record rather than of the OCR text, so it sees a radius whichever lane
    read it -- the callout reader, the VLM, or an operator edit.
    """
    values: list[float] = []
    for dim in ir.get("dimensions") or []:
        if not isinstance(dim, dict) or str(dim.get("type") or "") != "radius":
            continue
        target = str(dim.get("target") or "").strip().lower()
        if target not in (eid.lower(), f"{eid.lower()}.r"):
            continue
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            values.append(value)
    if len(set(values)) != 1:
        return None                        # none stated, or two that disagree
    return values[0]


def round_corners_from_ink(
    ir: dict[str, Any],
    geom: "CVGeometry",
    *,
    image_path: Path,
    w_mm: float,
    h_mm: float,
) -> tuple[dict[str, Any], list[str]]:
    """Give a rectangular plate the corner radii the drawing DRAWS.

    A sheet rounds a corner without always dimensioning it -- 590-260625-9253-MH draws
    its top two corners round and states no `R` anywhere -- so `corner_radius_mm`, which
    reads a stated radius, has nothing to find and the plate ships square.

    `measure_corner_radii` reads them off the part's interior and accepts them only in
    symmetric groups, which is what keeps a diagonal cut, a rotated scan or a leader
    crossing a corner from becoming a fillet; its docstring carries the six drawings that
    rule was measured against. Here the only remaining question is whether the entity is
    a plain rectangle -- a measured profile or a rebuilt outline already describes its
    own corners and is left alone.
    """
    if not ir or geom is None or geom.outline is None or w_mm <= 0 or h_mm <= 0:
        return ir, []
    entities = ir.get("entities") or []
    target = None
    for op in ir.get("ops") or []:
        if isinstance(op, dict) and op.get("kind") == "extrude" and op.get("profile"):
            target = str(op["profile"])
            break
    if target is None and len(entities) == 1:
        target = str((entities[0] or {}).get("id") or "")
    if not target:
        return ir, []
    rect = next((e for e in entities
                 if isinstance(e, dict) and str(e.get("id") or "") == target
                 and e.get("kind") == "rect"), None)
    if rect is None:
        return ir, []                      # a path or polygon already states its corners
    from factory_kernel.paths import rounded_rect_path

    from .geometry_cv import measure_corner_radii

    radii = measure_corner_radii(image_path, geom.outline, part_mm=(w_mm, h_mm))
    if not radii:
        return ir, []
    # THE SHEET SAYS HOW BIG, THE INK SAYS WHICH CORNERS. When the drawing states a
    # radius against this outline it is a callout -- rank 5 -- and a measurement off the
    # page is rank 4; letting the measurement win inverts the order the whole reader is
    # built on. MEASURED 2026-09-13 on 4117-260702-1322-NGN, whose sheet says `R6` and
    # whose corners measure 6.11: close enough to confirm the reading, and still the
    # wrong number to build from. The measurement keeps the job it is better at -- a
    # stated radius never says WHICH corners it applies to, and this one does.
    stated = _stated_outline_radius(ir, target)
    source = "ink"
    if stated is not None:
        radii = {k: stated for k in radii}
        source = "callout"
    try:
        rw, rh = float(rect.get("width") or 0.0), float(rect.get("height") or 0.0)
    except (TypeError, ValueError):
        return ir, []
    if rw <= 0 or rh <= 0:
        return ir, []
    path = rounded_rect_path(rw, rh, radii, eid=target)
    if len(path.get("segments") or []) <= 4:
        return ir, []                      # every radius was capped away: still a rect
    out = dict(ir)
    out["entities"] = [path if e is rect else e for e in entities]
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    # Only a radius NOBODY WROTE DOWN is a measured one, and only that one needs the
    # operator to confirm it (`standing_notes`). A stated radius applied to the corners
    # the ink found is an applied callout, and says so.
    md["corner_radii_from_ink" if source == "ink" else "corner_radii_from_callout"] = radii
    out["metadata"] = md
    return out, [f"corner_radii[{source}]=" + ",".join(
        f"{k}:{v}" for k, v in sorted(radii.items()))]


def measure_unread_slot_lengths(
    ir: dict[str, Any],
    geom: "CVGeometry",
    *,
    image_path: Path,
    w_mm: float,
    h_mm: float,
) -> tuple[dict[str, Any], list[str]]:
    """Give a slot its LENGTH from the drawn ink when the sheet stated only its width.

    `parse_slot_callouts` reads `Slot Width: 12` with no length -- the form a drawing
    uses when it dimensions an obround by its width and by the distance between its arc
    centres -- and `_slots_from_callouts` then models it as long as it is wide and marks
    `slot_length_unread`. The length is on the page, drawn, and this is the same
    measurement the `n-φd長穴` fitter uses: the region the slot's outline encloses.

    MEASURED 2026-09-13 on 590-260625-9253-MH: a 24 x 12 obround at (20, 30) in a
    40 x 50 plate, shipped 12 x 12 with its long axis across the part. The ink reads
    11.43 x 23.33 at 0 degrees -- and the short axis agreeing with the stated 12 is what
    makes the long one believable.

    The WIDTH stays the sheet's: the enclosed region reads short by the line width on
    both axes, and that shortfall calibrates the length. Same rule as the callout
    fitter, for the same reason.
    """
    if not ir or geom is None or geom.outline is None:
        return ir, []
    try:
        unread = int(((ir.get("metadata") or {}).get("slot_length_unread")) or 0)
    except (TypeError, ValueError):
        unread = 0
    if unread <= 0 or w_mm <= 0 or h_mm <= 0:
        return ir, []
    from .geometry_cv import SLOT_ASPECT_MIN, SLOT_WIDTH_REL_TOL, measure_drawn_oriented

    fitted: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    for f in ir.get("features") or []:
        if not isinstance(f, dict) or f.get("kind") != "feature":
            continue
        if str(f.get("feature_type") or "") not in ("slot", "obround"):
            continue
        params = f.get("params") or {}
        try:
            width = float(params.get("width") or 0.0)
            length = float(params.get("length") or 0.0)
        except (TypeError, ValueError):
            continue
        # Only the ones the sheet left unmeasured: a slot as long as it is wide.
        if width <= 0 or length > width * SLOT_ASPECT_MIN:
            continue
        centre = f.get("center") or []
        if len(centre) != 2:
            continue
        got = measure_drawn_oriented(
            image_path, geom.outline, part_mm=(w_mm, h_mm),
            centre_mm=(float(centre[0]), float(centre[1])), width_mm=width,
        )
        if got is None:
            continue
        lo, hi, ang = got
        if lo <= 0 or abs(lo - width) > width * SLOT_WIDTH_REL_TOL:
            notes.append("slot_len_width_disagrees=%s@%.1f" % (f.get("id"), lo))
            continue                      # the region swallowed something else
        if hi / lo < SLOT_ASPECT_MIN:
            notes.append("slot_len_not_elongated=%s@%.1f" % (f.get("id"), hi / lo))
            continue                      # drawn round: the sheet's square reading stands
        measured = hi + max(0.0, width - lo)
        fitted[str(f.get("id"))] = {
            **f,
            "params": {**params, "length": round(measured, 2),
                       "width": round(width, 2), "angle": round(float(ang), 1)},
        }
        notes.append("slot_len_from_ink=%s@%.2f" % (f.get("id"), round(measured, 2)))
    if not fitted:
        return ir, notes
    out = dict(ir)
    out["features"] = [
        fitted.get(str(f.get("id")), f) if isinstance(f, dict) else f
        for f in (out.get("features") or [])
    ]
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    # What the ink answered is no longer unread. The note the operator gets is derived
    # from this count (`standing_notes`), so it has to come down with the reading.
    md["slot_length_unread"] = max(0, unread - len(fitted))
    if not md["slot_length_unread"]:
        md.pop("slot_length_unread")
    md["slot_lengths_from_ink"] = sorted(fitted)
    out["metadata"] = md
    return out, notes


def fit_slots_from_ink(
    ir: dict[str, Any],
    geom: "CVGeometry",
    *,
    ocr_text: str,
    image_path: Path,
    w_mm: float,
    h_mm: float,
) -> tuple[dict[str, Any], list[str]]:
    """Turn the holes a `n-phi d長穴` callout names into real slots, using the drawn ink.

    THE CALLOUT SAYS HOW MANY AND HOW WIDE; THE INK SAYS HOW LONG. `3-Φ12長穴` gives three
    slots of width 12 and no length at all -- the length is dimensioned on the view, or
    not dimensioned -- so the sheet alone can only ever produce round holes of the stated
    width, which is what shipped with a `slot_length_note` beside it (074-NAM).

    A measurement is believed only when its SHORT axis agrees with the width the sheet
    states. That is the check that matters: where a leader line lands on a hole, the
    enclosed region swallows it and the short axis comes back 20 % wide, and such a
    reading is dropped rather than used (MEASURED 2026-09-12 -- two of this sheet's three
    slots measure cleanly, the third has the `3-Φ12長穴` leader running into it).

    Which holes ARE the slots is then decided by the callout's count, not by how many
    happened to measure well: the elongated ones first, and if they are fewer than the
    count, their row-mates -- holes of the same size on the same line, which is what one
    callout naming three of them means. The length is the median of the readings that
    were believed, so a single stretched measurement cannot carry the set.
    """
    # This measures pixels against millimetres, so with no millimetres there is nothing
    # to measure against. Its two sibling lanes refuse the same way; a caller that finds
    # this function directly should not have to know that the size can be absent.
    if not w_mm or not h_mm or w_mm <= 0 or h_mm <= 0:
        return ir, []
    from factory_kernel.hole_pattern import slot_callouts_by_width

    from .geometry_cv import SLOT_ASPECT_MIN, SLOT_WIDTH_REL_TOL, measure_drawn_oriented

    callouts = slot_callouts_by_width(ocr_text or "")
    if not callouts or geom.outline is None:
        return ir, []
    holes = [f for f in (ir.get("features") or [])
             if isinstance(f, dict) and f.get("kind") == "hole"]
    if not holes:
        return ir, []

    def _extent(hole, width):
        c = hole.get("center") or [0, 0]
        return measure_drawn_oriented(
            image_path, geom.outline, part_mm=(w_mm, h_mm),
            centre_mm=(float(c[0]), float(c[1])), width_mm=width,
        )

    notes: list[str] = []
    converted: dict[str, dict[str, Any]] = {}
    for count, width in callouts:
        cands = [h for h in holes
                 if str(h.get("id")) not in converted
                 and abs(float(h.get("diameter") or 0) - width) <= width * SLOT_WIDTH_REL_TOL]
        if not cands:
            continue
        measured = []
        for h in cands:
            got = _extent(h, width)
            if got is None:
                continue
            lo, hi, ang = got
            if lo <= 0 or abs(lo - width) > width * SLOT_WIDTH_REL_TOL:
                continue                     # the region swallowed something else
            measured.append((h, lo, hi, ang))
        elongated = [m for m in measured if m[2] / m[1] >= SLOT_ASPECT_MIN]
        if not elongated:
            continue                         # nothing drawn long: they stay holes
        # CALIBRATE THE LENGTH AGAINST THE WIDTH WE KNOW. What is measured is the region
        # the ring ENCLOSES, so both axes read short by the line width -- on this sheet
        # 11.2 against a stated 12. The short axis has a known true value, so the same
        # shortfall corrects the long one: 15.86 + (12 - 11.2) = 16.7, against a slot the
        # drawing dimensions as 12 + 5. Without it every slot is modelled about a
        # millimetre short.
        lengths = sorted(m[2] + max(0.0, width - m[1]) for m in elongated)
        length = lengths[len(lengths) // 2]
        # THE WAY THEY ARE DRAWN, not one of two ways. Every slot under one callout is
        # the same feature repeated, so the average of what was measured is the
        # callout's angle and a single swallowed region cannot swing it.
        angle = _mean_axis_deg([m[3] for m in elongated])
        chosen = [m[0] for m in elongated]
        if len(chosen) < count:
            # The line the measured slots share. That is a fact about how they are LAID
            # OUT, not about which way each one points -- a row of angled slots is still
            # a row -- so it is the axis their centres vary least along.
            axis = _shared_axis([m[0] for m in elongated])
            lines = [float((m[0].get("center") or [0, 0])[axis]) for m in elongated]
            for h in cands:
                if len(chosen) >= count or h in chosen:
                    continue
                v = float((h.get("center") or [0, 0])[axis])
                if any(abs(v - ln) <= width for ln in lines):
                    chosen.append(h)
        for h in chosen[:count]:
            hid = str(h.get("id") or "")
            c = h.get("center") or [0, 0]
            converted[hid] = {
                "kind": "feature", "id": hid, "feature_type": "slot",
                "center": [float(c[0]), float(c[1])],
                "params": {"length": round(float(length), 2),
                           "width": round(float(width), 2),
                           "angle": round(float(angle), 1)},
                "source": "cv",
            }
        notes.append("slot_fit=%d@%gx%g" % (len(chosen[:count]), width, round(length, 2)))

    if not converted:
        return ir, []
    out = dict(ir)
    out["features"] = [
        converted.get(str(f.get("id")), f) if isinstance(f, dict) else f
        for f in (out.get("features") or [])
    ]
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    md["slots_fitted_from_ink"] = sorted(converted)
    out["metadata"] = md
    return out, notes


#: `3-24.5`: a count and a size with the φ lost. Not preceded or followed by another
#: digit, dot, dash or slash, so dates (`26-07-01`), addresses (`1-3-16`) and job numbers
#: (`260302-1668`) do not qualify.
_BARE_CALLOUT = re.compile(
    r"(?<![\d.\-－/])([1-9]\d?)\s*[-－]\s*(\d{1,2}(?:\.\d+)?)(?![\d.\-－/])"
)
#: How near a measured ring must be to the bare callout's size to count toward it.
BARE_CALLOUT_REL_TOL = 0.10


def _snap_to_bare_callout(geom: Any, ocr_text: str) -> dict[str, Any] | None:
    """A φ the OCR dropped, restored only when the ink agrees on count AND size.

    MEASURED 2026-09-24 on 7098-260302-1668-TN: the sheet's `3-φ24.5` reached the text as
    `3-24.5` (PaddleOCR drops φ), so no size was stated, and three rings measured at
    Ø23.26 / 23.26 / 25.51 shipped as three different holes. A bare `N-D` alone is too
    weak to be a callout; N rings of about D, measured independently, is the same
    statement read twice. Exactly N rings within 10 % of D, or nothing changes.
    """
    holes = [h for h in (getattr(geom, "holes", None) or []) if getattr(h, "diameter_mm", None)]
    if not holes:
        return None
    for m in _BARE_CALLOUT.finditer(ocr_text or ""):
        count, size = int(m.group(1)), float(m.group(2))
        if not (2 <= count <= 50 and 1.0 <= size <= 60.0):
            continue
        near = [h for h in holes if abs(float(h.diameter_mm) - size) <= BARE_CALLOUT_REL_TOL * size]
        if len(near) != count:
            continue
        was = [round(float(h.diameter_mm), 2) for h in near]
        for h in near:
            h.diameter_mm = size
        return {"callout": m.group(0), "count": count, "diameter": size, "measured": was}
    return None


#: The drawn outline must match the plate TURNED within this, and differ from it AS READ
#: by more than the second -- otherwise the reading's orientation stands.
TURN_MATCH_REL = 0.10
TURN_MISMATCH_REL = 0.25
_SWAPPED_PROP = {
    "w": "h", "h": "w", "x": "y", "y": "x", "cx": "cy", "cy": "cx",
    "center.x": "center.y", "center.y": "center.x",
    "corner.x": "corner.y", "corner.y": "corner.x",
}


def _turn_plate_to_drawing(ir: dict[str, Any], drawn_aspect: float) -> dict[str, Any] | None:
    """The plate as the DRAWING has it, when the reading has it the other way round.

    MEASURED 2026-09-25 on 097-260710-2233-BIN page 2, a 120 x 250 plate drawn upright:
    the vision model read it 250 x 120. Every ring the CV lane located was placed as a
    fraction of the DRAWN outline and scaled onto the READ plate, so nine correctly found
    holes landed in nonsense positions and one ran off the plate; asked with the plate
    turned, the same pass puts all nine on the sheet's 2-M8 / 4-φ7 / 3-φ10 pattern.

    A plate is the same part turned, so the drawing's orientation costs nothing and makes
    every position consistent. Only a single rectangular plate, not near-square, whose
    only features are holes (turned with it, and re-placed by CV anyway); anything else
    keeps the reading.
    """
    ents = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    if len(ents) != 1 or str(ents[0].get("kind") or "") != "rect" or not drawn_aspect:
        return None
    try:
        w, h = float(ents[0].get("width") or 0), float(ents[0].get("height") or 0)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0 or drawn_aspect <= 0:
        return None
    read, turned = w / h, h / w
    if abs(read - 1.0) < 0.15:
        return None                                  # near-square: orientation says nothing
    if abs(drawn_aspect - turned) > TURN_MATCH_REL * turned:
        return None
    if abs(drawn_aspect - read) <= TURN_MISMATCH_REL * read:
        return None
    if any(isinstance(f, dict) and f.get("kind") != "hole" for f in (ir.get("features") or [])):
        return None
    out = copy.deepcopy(ir)
    plate = next(e for e in out["entities"] if isinstance(e, dict))
    plate["width"], plate["height"] = h, w
    corner = plate.get("corner") or [0.0, 0.0]
    plate["corner"] = [corner[1], corner[0]]
    for f in out.get("features") or []:
        c = f.get("center") if isinstance(f, dict) else None
        if isinstance(c, list) and len(c) >= 2:
            f["center"] = [c[1], c[0], *c[2:]]
    for d in out.get("dimensions") or []:
        if not isinstance(d, dict):
            continue
        root, dot, prop = str(d.get("target") or "").partition(".")
        if dot and prop.lower() in _SWAPPED_PROP:
            d["target"] = f"{root}.{_SWAPPED_PROP[prop.lower()]}"
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    md["plate_turned_to_drawing"] = {"read": [w, h], "turned": [h, w],
                                     "drawn_aspect": round(float(drawn_aspect), 4)}
    out["metadata"] = md
    return out


def _record_unstated_sizes(ir: dict[str, Any], printed: list[float]) -> dict[str, Any]:
    """Count the CV-stamped holes whose size matches no stated size (5 %), on the record
    `standing_notes` reads as `hole_diameter_unread`."""
    stamped = [f for f in (ir.get("features") or [])
               if isinstance(f, dict) and f.get("kind") == "hole" and f.get("source") == "cv"]
    off = [f for f in stamped
           if not any(abs(float(f.get("diameter") or 0) - p) <= 0.05 * p for p in printed if p > 0)]
    if not off:
        return ir
    out = dict(ir)
    md = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    md["hole_diameter_unread"] = max(int(md.get("hole_diameter_unread") or 0), len(off))
    out["metadata"] = md
    return out


def apply_cv_to_pipeline_ir(
    ir: dict[str, Any] | None,
    *,
    image_path: Path | None,
    ocr_text: str,
    part_family: str = "unknown",
) -> tuple[dict[str, Any] | None, dict[str, Any], float]:
    """Merge live OpenCV topology into Pipeline A IR.

    Returns ``(ir, cv_meta, confidence_boost)``. Boost is additive (0..0.08).
    """
    meta: dict[str, Any] = {"cv_live": False, "cv_applied": False}
    if not CV_LIVE:
        meta["cv_notes"] = ["disabled"]
        return ir, meta, 0.0
    if image_path is None or not Path(image_path).is_file():
        meta["cv_notes"] = ["no_image"]
        return ir, meta, 0.0

    # What the sheet says about the part, handed to the detector so the crop pass can
    # be checked against it: the mm extent, the hole count it accounts for, the chain
    # stations it dimensions, and the φ sizes it prints.
    from factory_kernel.dimension_chain import stations_from_text
    from factory_kernel.feature_cap import expected_hole_count, stated_hole_sizes

    pre_w, pre_h = _profile_extent_mm(ir) if isinstance(ir, dict) else (None, None)
    part_mm = (float(pre_w), float(pre_h)) if pre_w and pre_h else None
    expected_n = expected_hole_count(ocr_text or "")[0] or None
    st_x = stations_from_text(ocr_text or "", pre_w) if pre_w else []
    st_y = stations_from_text(ocr_text or "", pre_h) if pre_h else []
    # Every size the sheet states, not only the ones spelled with a φ -- a tapped hole
    # called out `4-M8` states 8 mm as plainly as `4-φ8` does. See `stated_hole_sizes`.
    printed = [v for v in stated_hole_sizes(ocr_text or "") if 0.8 <= v <= 50.0]
    geom = extract_cv_geometry(
        Path(image_path),
        expect_aspect=(float(pre_w) / float(pre_h)) if part_mm else None,
        prior_bbox=_outline_prior(Path(image_path)),
        part_mm=part_mm,
        expected_holes=expected_n,
        stations=(st_x, st_y) if (st_x or st_y) else None,
        printed_mm=printed or None,
    )
    # The drawing's orientation, when the reading turned the plate -- and the pass asked
    # again in that frame, because every mm this lane measures is scaled by the plate.
    turned = (
        _turn_plate_to_drawing(ir, float(geom.outline.aspect))
        if isinstance(ir, dict) and geom.available and geom.outline is not None else None
    )
    if turned is not None:
        ir = turned
        pre_w, pre_h = _profile_extent_mm(ir)
        part_mm = (float(pre_w), float(pre_h))
        st_x = stations_from_text(ocr_text or "", pre_w)
        st_y = stations_from_text(ocr_text or "", pre_h)
        geom = extract_cv_geometry(
            Path(image_path),
            expect_aspect=float(pre_w) / float(pre_h),
            prior_bbox=_outline_prior(Path(image_path)),
            part_mm=part_mm,
            expected_holes=expected_n,
            stations=(st_x, st_y) if (st_x or st_y) else None,
            printed_mm=printed or None,
        )
        meta["plate_turned_to_drawing"] = ir["metadata"]["plate_turned_to_drawing"]
    if not printed:
        bare = _snap_to_bare_callout(geom, ocr_text)
        if bare:
            meta["cv_bare_callout_snap"] = bare
    meta.update(geom.to_metadata())
    meta["cv_live"] = True
    if geom.holes and any(h.corroborated_by for h in geom.holes):
        meta["cv_corroborated_by"] = sorted({h.corroborated_by for h in geom.holes if h.corroborated_by})
        meta["cv_chain_stations"] = {"x": st_x, "y": st_y}
    if not geom.available:
        repaired, bolt_meta = repair_disk_bolts_from_ocr(ir, ocr_text, part_family=part_family)
        if bolt_meta.get("ocr_bolt_repair") and isinstance(repaired, dict):
            meta.update(bolt_meta)
            meta["cv_applied"] = True
            meta["cv_role"] = "ocr_pcd_bolts"
            md = dict(repaired.get("metadata") or {})
            md.update(meta)
            repaired["metadata"] = md
            return repaired, meta, 0.05
        return ir, meta, 0.0

    boost = 0.0
    working = dict(ir) if isinstance(ir, dict) else None
    w_mm, h_mm = (None, None)
    if working:
        w_mm, h_mm = _profile_extent_mm(working)
    hole_d = _hole_diameter_mm(working or {}, ocr_text)
    thickness = _thickness_mm(working or {}, ocr_text)

    # Aspect corroboration inputs
    aspect_mm = None
    if w_mm and h_mm and h_mm > 0:
        aspect_mm = w_mm / h_mm
    ocr_hole_count = None
    pattern = parse_hole_pattern(ocr_text or "")
    if pattern.count:
        ocr_hole_count = pattern.count
    elif working:
        ocr_hole_count = len(_bolt_features(working)) or None

    agreed = corroborates(geom, ocr_hole_count=ocr_hole_count, aspect_mm=aspect_mm)
    meta["cv_corroborated"] = bool(agreed)

    # Path 1: OCR IR empty / no entities → CV proposal scaled by OCR numbers.
    ents = (working or {}).get("entities") or []
    if (working is None or not ents) and geom.outline is not None:
        # Prefer disk OD from OCR diameters when family is disk.
        if part_family in ("disk", "flange") and (w_mm is None or h_mm is None):
            dias = sorted(
                {d.value for d in parse_ocr_dimensions(ocr_text or "") if d.kind == "diameter"},
                reverse=True,
            )
            if dias:
                w_mm = h_mm = float(dias[0])
        cv_ir = build_cv_ir(
            geom,
            width_mm=w_mm,
            height_mm=h_mm,
            thickness_mm=thickness,
            hole_diameter_mm=hole_d,
            corroborated=agreed,
        )
        if cv_ir is not None:
            meta["cv_applied"] = True
            meta["cv_role"] = "primary_proposal"
            boost = 0.06 if agreed else 0.03
            return cv_ir, meta, boost

    if working is None:
        return ir, meta, 0.0

    # Path 2: stamp CV metadata always when outline seen.
    md = dict(working.get("metadata") or {}) if isinstance(working.get("metadata"), dict) else {}
    md.update({k: v for k, v in meta.items()})
    working["metadata"] = md

    # Path 3: inject / repair hole placement when OCR geometry exists but bolts missing.
    sized = any(h.diameter_mm for h in geom.holes)
    # WHAT CV MAY REPLACE. The holes already on the IR carry their own provenance. A
    # lay-out (`midline_default`, `callout_layout`) is a guess and any corroborated CV
    # set beats it. A hole the vision lane PLACED and bound a dimension to is a
    # reading, and only station-grade CV evidence -- a chain station or an ink
    # station under the circle -- outranks it. MEASURED 2026-09-11 on 074-NAM: four
    # VLM holes bound to x = 10 / 143 / 143 / 10 (the sheet's own chain) were replaced
    # by seven size-matched circles from a dense ladder level, none on a station.
    existing = _bolt_features(working)
    placed_sources = {"midline_default", "callout_layout"}
    existing_is_layout = (not existing) or all(
        str(f.get("position_source") or "") in placed_sources for f in existing
    )
    cv_station_grade = any(
        getattr(h, "corroborated_by", "") in STATION_GRADE for h in geom.holes
    )
    cv_may_replace = existing_is_layout or cv_station_grade or _degenerate_bolts(working)
    if geom.holes and not cv_may_replace:
        meta["cv_holes_withheld"] = {
            "cv_count": len(geom.holes),
            "by": sorted({getattr(h, "corroborated_by", "") for h in geom.holes}),
            "kept": [str(f.get("position_source") or "") for f in existing],
        }
    if (geom.holes and w_mm and h_mm and (hole_d or sized) and cv_may_replace
            and _needs_cv_holes(working, ocr_text, cv_holes=len(geom.holes))):
        before = len(_bolt_features(working))
        working = _stamp_cv_holes(
            working, geom, width_mm=float(w_mm), height_mm=float(h_mm),
            hole_d=float(hole_d) if hole_d else None,
        )
        after = len(_bolt_features(working))
        if after > 0:
            # Even a partial Hough hit (fewer than VLM origin holes) is progress;
            # Path 5 may still promote a full OCR P.C.D pattern afterward.
            meta["cv_applied"] = True
            meta["cv_role"] = "hole_topology" if after >= before else "hole_topology_partial"
            md = dict(working.get("metadata") or {})
            md.update(meta)
            working["metadata"] = md
            boost = 0.08 if agreed and after >= before else 0.05

    # A MEASURED SIZE THE SHEET DOES NOT STATE IS SAID SO. The merge compares every hole
    # with the stated sizes (D4), but it runs before this lane stamps its rings, so a ring
    # the ink measured at a size matching nothing printed arrived unremarked. MEASURED
    # 2026-09-24 on 143-260302-5738-NGN page 1: the φ22.3 hole measured Ø18.92 on a sheet
    # whose only readable size is `8-4.5キリ`.
    if printed and str(meta.get("cv_role") or "").startswith("hole_topology"):
        working = _record_unstated_sizes(working, printed)

    # Path 4: outline aspect corroboration soft boost only.
    if not meta.get("cv_applied") and geom.outline is not None and agreed:
        meta["cv_applied"] = True
        meta["cv_role"] = "corroboration_only"
        boost = 0.03
        md = dict(working.get("metadata") or {})
        md.update(meta)
        working["metadata"] = md

    # Path 5: OCR P.C.D bolt repair — beats weak Hough on multi-view flanges.
    # Compare against *placed* bolts, not raw Hough hits: multi-view pages often
    # detect many circles while _stamp_cv_holes only keeps a partial set.
    ocr_pattern = parse_hole_pattern(ocr_text or "")
    placed_bolts = len(_bolt_features(working))
    prefer_ocr = bool(
        ocr_pattern.count >= 2
        and (
            placed_bolts + 1 < ocr_pattern.count
            or _degenerate_bolts(working)
            or not meta.get("cv_applied")
        )
    )
    if prefer_ocr:
        repaired, bolt_meta = repair_disk_bolts_from_ocr(
            working, ocr_text, part_family=part_family
        )
        if bolt_meta.get("ocr_bolt_repair") and isinstance(repaired, dict):
            working = repaired
            meta.update(bolt_meta)
            meta["cv_applied"] = True
            meta["cv_role"] = "ocr_pcd_bolts"
            boost = max(boost, 0.07)
            md = dict(working.get("metadata") or {})
            md.update(meta)
            working["metadata"] = md

    # EVERY INK LANE MEASURES AGAINST THE PLATE'S SIZE, so none of them can run until
    # there is one. Each declines on its own for a size of zero; none of them can be
    # CALLED with None, and `float(None)` raises -- which is not a declined lane, it is
    # the job. MEASURED 2026-09-13 on RK01-00-002: a run where the extent came back
    # unset ended `status: failed`, `entities: []`, no geometry for the operator at all,
    # from three lanes that had nothing to do and were asked anyway. The guard one
    # block above (`geom.holes and w_mm and h_mm`) is the same question; these three
    # were simply never asked it.
    if w_mm and h_mm and float(w_mm) > 0 and float(h_mm) > 0:
        _w, _h = float(w_mm), float(h_mm)
        working, slot_notes = fit_slots_from_ink(
            working, geom, ocr_text=ocr_text, image_path=Path(image_path),
            w_mm=_w, h_mm=_h,
        )
        if slot_notes:
            meta.setdefault("cv_notes", []).extend(slot_notes)
        working, len_notes = measure_unread_slot_lengths(
            working, geom, image_path=Path(image_path), w_mm=_w, h_mm=_h,
        )
        if len_notes:
            meta.setdefault("cv_notes", []).extend(len_notes)
        working, corner_notes = round_corners_from_ink(
            working, geom, image_path=Path(image_path), w_mm=_w, h_mm=_h,
        )
        if corner_notes:
            meta.setdefault("cv_notes", []).extend(corner_notes)
    else:
        meta.setdefault("cv_notes", []).append("ink_lanes_skipped:no_plate_size")
    return working, meta, boost
