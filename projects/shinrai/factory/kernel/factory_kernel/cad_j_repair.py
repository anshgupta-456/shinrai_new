"""CAD-J repair loop — mutate SketchIR from verify failures, then re-verify.

This is the deterministic "repair loop or human review" bridge: when verify
finds a fixable mismatch (dimension drift, missing plate dims, hole count),
apply a repair operator and re-run verify.  Unfixable failures still emit
needs_clarify.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.hole_normalize import normalize_holes_in_plate
from factory_kernel.hole_pattern import parse_hole_pattern
from factory_kernel.ir import SketchIR, parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints


_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _clone_ir(ir: SketchIR) -> dict[str, Any]:
    return copy.deepcopy(ir.model_dump())


def _apply_dimension_match(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    tol: float = 0.6,
) -> dict[str, Any] | None:
    """If OCR has two distinct linear dims and IR rect differs, force rect to OCR."""
    # Accept family hint from metadata if available, otherwise default plate.
    family_hint = "plate"
    meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    if isinstance(meta.get("part_family"), str):
        family_hint = meta["part_family"]
    elif isinstance(meta.get("fugu"), dict) and isinstance(meta["fugu"].get("part_family"), str):
        family_hint = meta["fugu"]["part_family"]
    graph = build_constraint_graph(ocr_text, part_family=family_hint)
    candidates = graph.distinct_linear_candidates()
    if len(candidates) < 2:
        return None

    ent = None
    idx = -1
    for i, e in enumerate(ir_dict.get("entities") or []):
        if isinstance(e, dict) and e.get("kind") == "rect":
            ent = e
            idx = i
            break
    if not ent or idx < 0:
        return None

    w = _safe_float(ent.get("width"))
    h = _safe_float(ent.get("height"))
    target_w, target_h = candidates[0], candidates[1]
    if w is None or h is None:
        return None

    if abs(w - target_w) > tol or abs(h - target_h) > tol:
        ent = dict(ent)
        ent["width"] = target_w
        ent["height"] = target_h
        ir_dict["entities"][idx] = ent
        return ir_dict
    return None


def _repair_hole_count(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """If OCR calls out N holes and IR has fewer, try to redistribute existing holes."""
    graph = build_constraint_graph(ocr_text, part_family=ir_dict.get("part_family", "plate"))
    expected = graph.expected_hole_count
    if expected < 2:
        return None

    features = list(ir_dict.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    if len(holes) >= expected:
        return None
    # A ROW OF GUESSES IS NOT WORTH A LOCATED HOLE. This replaces every existing hole
    # with an evenly-spaced midline row, which is right when there is nothing to lose and
    # wrong the moment any hole was actually placed: `midline_default` is the weakest
    # source in the vocabulary and a CV ring on an ink station or a read coordinate is
    # among the strongest, so the swap inverts the evidence order the whole pipeline is
    # built on. MEASURED 2026-09-12 on an 80 x 80 flange: five holes corroborated by ink
    # stations became twelve in a line down the middle of the plate.
    #
    # WHERE THE LINE IS. One hole is a position; two or more are a PATTERN. The repair's
    # own contract is to "redistribute existing holes", and redistributing a single hole
    # into a row is exactly that -- a lone hole at the plate's centre is the shape the
    # vision model returns when it must put one somewhere, and `test_a_model_supplied_
    # centre_is_proposed_not_read` records that such a hole reaches the IR labelled
    # `read`, indistinguishable from a real reading. Spreading it out loses nothing.
    #
    # Two or more located holes at distinct places already describe a spacing the sheet
    # produced, and a uniform midline row carries none: replacing them destroys evidence
    # to satisfy a count. Holes that were themselves laid out never count -- re-laying
    # out a lay-out loses nothing either.
    from factory_kernel.ir import LAID_OUT_POSITION_SOURCES

    located = {
        (round(_safe_float((h.get("center") or [0, 0])[0]) or 0.0, 3),
         round(_safe_float((h.get("center") or [0, 0])[1]) or 0.0, 3))
        for h in holes
        if str(h.get("position_source") or "read") not in LAID_OUT_POSITION_SOURCES
    }
    if len(located) >= 2:
        return None

    # Find plate dims for redistribution
    plate = None
    for e in ir_dict.get("entities") or []:
        if isinstance(e, dict) and e.get("kind") == "rect":
            plate = e
            break
    if not plate:
        return None

    w = _safe_float(plate.get("width")) or 0
    h = _safe_float(plate.get("height")) or 0
    if w <= 0 or h <= 0:
        return None

    if holes:
        dia = _safe_float(holes[0].get("diameter")) or 10
    else:
        # ZERO holes modelled is the case this repair exists for — a sheet that states
        # `2-6.6キリ` and a solid with nothing in it. The old guard read the diameter from
        # `holes[0]` and so returned here, which meant the operator was told "4 called
        # out, 0 modelled" by a repair that had already declined to model any.
        # The callout carries the size; if it does not, DECLINE. A hole of invented
        # DIAMETER is worse than the honest gap, because it looks machinable.
        dia = parse_hole_pattern(ocr_text).diameter or 0.0
        if dia <= 0:
            return None
    # Create a single row of N holes centered along plate midline, evenly spaced
    margin = max(dia, min(w, h) * 0.15)
    usable = w - 2 * margin
    if usable <= 0:
        return None

    count = expected
    new_holes: list[dict[str, Any]] = []
    if count == 1:
        xs = [w / 2]
    else:
        step = usable / (count - 1)
        xs = [margin + step * i for i in range(count)]
    y = h / 2
    for i, x in enumerate(xs):
        new_holes.append(
            {
                "kind": "hole",
                "id": f"h_repair_{i}",
                "diameter": dia,
                "center": [round(x, 3), round(y, 3)],
                # The count is a reading (the n-phi callout); this ROW is not. Stamped so
                # the placeholder is distinguishable from a located hole everywhere it
                # travels, not only in the clarify list beside it.
                "position_source": "midline_default",
            }
        )

    # Remove old holes, keep non-hole features
    kept = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
    kept.extend(new_holes)
    ir_dict["features"] = kept
    return ir_dict


def _repair_bend_to_l_profile(
    ir_dict: dict[str, Any],
    ocr_text: str,
) -> dict[str, Any] | None:
    """Replace a flat-plate IR with an L-profile + sheet_bend when OCR says formed."""
    ops = ir_dict.get("ops") or []
    if any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in ops):
        return None
    if any(isinstance(o, dict) and o.get("kind") == "revolve" for o in ops):
        return None
    entities = ir_dict.get("entities") or []
    if any(isinstance(e, dict) and e.get("kind") == "polygon" for e in entities):
        return None

    blob = ocr_text or ""
    blob_l = blob.lower()
    # Case-insensitive: PixelRAG emits "L型" / "L-Bracket" / "flange".
    is_l = bool(re.search(r"l\s*型|l-profile|angle\s*bracket|l-bracket", blob_l, re.I)) or ("Ｌ型" in blob)
    is_bend = is_l or bool(
        re.search(
            r"曲げ|ベンド|板金|ブラケット|flange|bracket|sheet\s*metal|\bbend",
            blob,
            re.I,
        )
    )
    if not is_bend:
        return None

    family = "l_profile" if is_l else "sheet_metal_bend"
    bend_meta = _infer_bend_meta_from_ocr(blob)
    graph = build_constraint_graph(ocr_text, part_family=family, bend=bend_meta)
    bend_ir, _conf = ir_from_constraints(graph, ocr_text)
    if not bend_ir:
        return None
    if not any(isinstance(o, dict) and o.get("kind") == "sheet_bend" for o in (bend_ir.get("ops") or [])):
        return None

    # Preserve OCR / provenance metadata from the failed flat IR.
    out = copy.deepcopy(bend_ir)
    base_meta = ir_dict.get("metadata") if isinstance(ir_dict.get("metadata"), dict) else {}
    out_meta = dict(out.get("metadata") or {})
    for key in ("ocr_text", "document_context_text", "doc_markdown", "designer_brief", "designer_hero_page"):
        if key in base_meta and key not in out_meta:
            out_meta[key] = base_meta[key]
    out_meta["cad_j_bend_repair"] = True
    out_meta["part_family"] = family
    out["metadata"] = out_meta
    out["clarify"] = []
    return out


#: Words naming a forming OPERATION or a formed vessel. Deliberately absent: the
#: part-name nouns `bracket`, `flange`, `rib`/リブ and `溶接` -- and `sheet metal`/`板金`,
#: which name a MATERIAL LANE that a flat blank belongs to as much as a bent one
#: (tests/test_flat_sheet_is_not_bent.py: adding it turned a flat 1394x654 blank into
#: a bracket with an invented 228.9 mm third dimension). A noun that names the
#: part or one of its features says nothing about whether it was bent -- a flat plate
#: called a mounting bracket is still flat -- and treating one as evidence told the
#: operator of a correct 38 x 80 x 3 plate that it needed a bend kernel
#: (RK01-00-002, 2026-09-11). A genuinely bent part says 曲げ, 展開 or shows ブラケット.
_BEND_EVIDENCE = re.compile(
    r"曲げ|曲り|折り|折曲|折り曲|ベンド|展開|受け皿|ホッパー|"
    r"(?<![A-Za-z])bend(?:ing|s)?(?![A-Za-z])|"
    r"(?<![A-Za-z])brake(?![A-Za-z])|flat\s*pattern|"
    r"(?<![A-Za-z])unfold(?:ed|ing)?(?![A-Za-z])|formed\s*part|"
    r"(?<![A-Za-z])(?:tray|hopper)s?(?![A-Za-z])|"
    r"(?<![A-Za-z])L[- ]?(?:profile|bracket|angle|字)|L型|アングル材?|ブラケット|"
    r"Side\s*View[\s\S]{0,200}?Total\s+Height",
    re.IGNORECASE,
)


def bend_evidence(ocr_text: str) -> str | None:
    """What in the text says this part is bent, or ``None``.

    MEASURED 2026-09-07 through the product API. `_infer_bend_meta_from_ocr` never asked
    whether the part was bent: its fallback takes "the top two distinct linears >= 20",
    which every drawing has, and then reads ANY R-number as the bend radius. On
    easy_drawing_1 -- a flat 80 x 80 x 8 flange whose four corners are R5 -- that returned
    {leg_a 80, leg_b 40, thickness 8, radius 5, angle 90} and the L-profile repair replaced
    the plate with a bracket extruded 160 mm. normaldrawing_1, whose sheet prints R551 and
    R576, is exposed to the same rule.

    A radius is not a bend. Two numbers are not a bend. The words above are.
    """
    m = _BEND_EVIDENCE.search(ocr_text or "")
    return m.group(0) if m else None


def _infer_bend_meta_from_ocr(ocr_text: str) -> dict[str, Any] | None:
    """Best-effort bend legs/thickness from PixelRAG markdown or dim harvest.

    Returns ``None`` unless the text ACTUALLY indicates a bend -- see `bend_evidence`.
    """
    text = ocr_text or ""
    if bend_evidence(text) is None:
        return None
    # Prefer explicit flange/web thickness over a stray t=2 from another item.
    # PixelRAG wraps labels as **Flange Thickness:** 10 mm
    thick = None
    for pat in (
        r"(?:Flange|Web)\s+Thickness[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"(?:板厚|厚さ)[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"(?<![A-Za-z])Thickness[:\*\s]*(\d+(?:\.\d+)?)\s*mm",
        r"t\s*=\s*(\d+(?:\.\d+)?)\s*mm",
    ):
        m = re.search(pat, text, re.I)
        if m:
            cand = float(m.group(1))
            # Prefer structural thicknesses (≥3mm) when present; keep scanning.
            if cand >= 3.0:
                thick = cand
                break
            if thick is None and cand >= 1.0:
                thick = cand

    # L-bracket overall / side-view legs (markdown-tolerant: **Overall Length:** 227 mm)
    leg_a = leg_b = None
    m = re.search(r"Overall\s+Length[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_a = float(m.group(1))
    m = re.search(r"Overall\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_b = float(m.group(1))
    # Side-view total height is often the better second leg for L-brackets.
    m = re.search(r"Side\s*View[\s\S]{0,200}?Total\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        leg_b = float(m.group(1))
    m = re.search(r"Total\s+Height[:\*\s]*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m and (leg_b is None or float(m.group(1)) < leg_b):
        # Prefer the smaller structural height when Overall Height is a bounding box.
        if leg_b is None or (50 <= float(m.group(1)) <= 400):
            leg_b = float(m.group(1)) if leg_b is None else min(leg_b, float(m.group(1)))
    if leg_a is None or leg_b is None:
        # Fall back to top two distinct linears excluding tiny thicknesses.
        from factory_kernel.merge import parse_ocr_dimensions

        linears = sorted(
            {d.value for d in parse_ocr_dimensions(text) if d.kind == "linear" and d.value >= 20},
            reverse=True,
        )
        if len(linears) >= 2:
            leg_a = leg_a or linears[0]
            leg_b = leg_b or linears[1]
    if not leg_a or not leg_b:
        return None
    thickness = thick or 2.0
    radius = max(thickness * 0.45, 1.0)
    m = re.search(r"R\s*(\d+(?:\.\d+)?)", text, re.I)
    if m:
        radius = float(m.group(1))
    return {
        "leg_a": leg_a,
        "leg_b": leg_b,
        "thickness": thickness,
        "radius": radius,
        "angle_deg": 90.0,
    }


def _repair_impossible_arc_to_chord(
    ir_dict: dict[str, Any], ocr_text: str
) -> dict[str, Any] | None:
    """Replace an arc that cannot exist with the straight line between its ends.

    An arc whose radius is under half its own chord describes no circle, and `path_points`
    refuses it rather than growing it to fit -- growing it would invent a fillet the drawing
    never called for. That refusal is right, and on its own it costs the whole part:
    MEASURED 2026-09-10, easy_drawing_1 reached dimension_assignment and then shipped NO-CAD,
    an 80 x 80 x 8 flange the operator never saw, over one segment claiming R5 across a 40 mm
    chord.

    ALWAYS EMIT, NEVER CLAIM. The chord is the one substitution that adds nothing: it is the
    shortest path between the endpoints the reader gave, so the corner comes out square
    instead of rounded and no material is invented anywhere. `path_geometry_invalid` stays on
    the job as a HARD blocker, so the part is built and reviewable but never quote-ready
    while a segment nobody could read is still in it.
    """
    from factory_kernel.paths import PathGeometryError, arc_centre

    out = copy.deepcopy(ir_dict)
    repaired: list[str] = []
    for ent in out.get("entities") or []:
        if not isinstance(ent, dict) or ent.get("kind") != "path":
            continue
        cursor = ent.get("start")
        for seg in ent.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            to = seg.get("to")
            if seg.get("kind") != "arc":
                cursor = to
                continue
            try:
                arc_centre(
                    (float(cursor[0]), float(cursor[1])),
                    (float(to[0]), float(to[1])),
                    float(seg.get("radius") or 0.0),
                    sweep=str(seg.get("sweep") or "ccw"),
                    large=bool(seg.get("large")),
                )
            except (PathGeometryError, TypeError, ValueError, IndexError):
                # Becomes a line to the SAME endpoint: the loop still closes where it did.
                seg["kind"] = "line"
                seg.pop("radius", None)
                seg.pop("sweep", None)
                seg.pop("large", None)
                repaired.append(str(ent.get("id") or "?"))
            cursor = to
    if not repaired:
        return None
    meta = out.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["arc_chord_repair"] = repaired
    return out


def _repair_self_crossing_outline(
    ir_dict: dict[str, Any], ocr_text: str
) -> dict[str, Any] | None:
    """An outline that crosses itself becomes the rectangle its own dimensions state.

    MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange (4-M8 on P.C.D85, 4-M5, Ø12
    centre). The vision lane emitted an eleven-segment loop that visits (62, 40),
    (80, 40) and (62, 60.1) three times each -- a notch traced back and forth, not a
    boundary. The arcs in it could not exist either, so the job carried
    `path_geometry_invalid` and a score of 0.00, and the part the operator was shown
    was a shape the drawing does not contain.

    The substitution adds nothing the sheet did not say: the replacement is the
    W x H the IR's OWN dimensions carry for that outline (`outline.w`, `outline.h` --
    read off the drawing, ranked by evidence like any other dimension), and it is only
    made when the traced boundary is self-crossing, which a legitimate profile -- an L,
    a T, a bracket -- never is. `outline_rebuilt` stays on the job as a blocker: corner
    radii and any real notch are NOT in the rebuilt profile, so it is reviewable and
    never quote-ready until a human has looked at the shape.
    """
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.merge import corner_radius_mm
    from factory_kernel.paths import path_revisits_a_vertex

    parsed = parse_sketch_ir(ir_dict)
    if not parsed.ir:
        return None
    crossing = {
        str(e.id) for e in parsed.ir.entities
        if type(e).__name__ == "PathEntity" and path_revisits_a_vertex(e)
    }
    if not crossing:
        return None

    stated: dict[str, dict[str, float]] = {}
    for dim in ir_dict.get("dimensions") or []:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "")
        eid, _, prop = target.partition(".")
        if eid in crossing and prop in ("w", "h"):
            try:
                value = float(dim.get("value"))
            except (TypeError, ValueError):
                continue
            if value > 0:
                stated.setdefault(eid, {})[prop] = value

    out = copy.deepcopy(ir_dict)
    rebuilt: list[str] = []
    rounded: dict[str, float] = {}
    entities = []
    for ent in out.get("entities") or []:
        eid = str(ent.get("id") or "") if isinstance(ent, dict) else ""
        wh = stated.get(eid)
        if not (isinstance(ent, dict) and ent.get("kind") == "path" and eid in crossing and wh
                and "w" in wh and "h" in wh):
            entities.append(ent)
            continue
        w, h = wh["w"], wh["h"]
        # THE CORNERS THE SHEET STATES ARE PART OF WHAT IT STATES. Rebuilding from the
        # overall alone squares off a blank the drawing draws rounded -- measured on the
        # 80 x 80 flange, `R5 (all four corners)`, shipped with four sharp corners.
        r = corner_radius_mm(ocr_text or "", min(w, h))
        if r and 0 < r < min(w, h) / 2:
            entities.append({
                "kind": "path", "id": eid, "start": [r, 0.0], "closed": True,
                "segments": [
                    {"kind": "line", "to": [w - r, 0.0]},
                    {"kind": "arc", "to": [w, r], "radius": r, "sweep": "ccw"},
                    {"kind": "line", "to": [w, h - r]},
                    {"kind": "arc", "to": [w - r, h], "radius": r, "sweep": "ccw"},
                    {"kind": "line", "to": [r, h]},
                    {"kind": "arc", "to": [0.0, h - r], "radius": r, "sweep": "ccw"},
                    {"kind": "line", "to": [0.0, r]},
                    {"kind": "arc", "to": [r, 0.0], "radius": r, "sweep": "ccw"},
                ],
            })
            rounded[eid] = r
        else:
            entities.append({
                "kind": "rect", "id": eid, "corner": [0.0, 0.0],
                "width": w, "height": h,
            })
        rebuilt.append(eid)
    if not rebuilt:
        return None
    out["entities"] = entities
    meta = out.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["outline_rebuilt_from_extent"] = rebuilt
        if rounded:
            # What the rebuild ACCOUNTED for, so the verifier can tell a profile that
            # reproduces the stated outline from one that merely fills its bounding box.
            meta["outline_rebuilt_corner_radius"] = rounded
    out["clarify"] = [
        *(out.get("clarify") or []),
        {
            "code": "outline_rebuilt",
            "message_en": (
                "The traced outline crossed itself, so the profile was rebuilt from the "
                "overall dimensions the drawing states. Corner radii and any notch are "
                "NOT in this profile — check the shape before quoting."
            ),
            "message_ja": (
                "読み取った輪郭が自己交差していたため、図面記載の外形寸法から輪郭を作り直しました。"
                "角R・切欠きは反映されていません。見積前に形状を確認してください。"
            ),
        },
    ]
    return out


_REPAIR_OPERATORS: list[tuple[str, Any]] = [
    ("arc_to_chord", _repair_impossible_arc_to_chord),
    ("self_crossing_outline", _repair_self_crossing_outline),
    ("bend_l_profile", _repair_bend_to_l_profile),
    ("dimension_match", _apply_dimension_match),
    ("hole_count", _repair_hole_count),
]


def repair_ir_from_verify(
    ir_dict: dict[str, Any],
    ocr_text: str,
    *,
    max_rounds: int = 3,
    tol_mm: float = 0.6,
) -> dict[str, Any]:
    """Run fixable repair operators until verify passes or no progress."""
    current = copy.deepcopy(ir_dict)
    parsed = parse_sketch_ir(current)
    if not parsed.ir:
        return current

    for _ in range(max_rounds):
        # Defer verify import to runtime to avoid circular import at module load.
        from factory_kernel.verify import verify_sketch_ir
        report = verify_sketch_ir(parsed.ir, ocr_text=ocr_text)
        if report.ok:
            break
        codes = {i.code for i in report.issues}

        repaired = False
        for name, operator in _REPAIR_OPERATORS:
            if name == "dimension_match" and ("dimension_mismatch" not in codes):
                continue
            if name == "hole_count" and ("feature_count_underfit" not in codes):
                continue
            if name == "arc_to_chord" and ("path_geometry_invalid" not in codes):
                continue
            if name == "self_crossing_outline" and not (codes & {
                "outline_self_crossing", "path_geometry_invalid",
                "dimension_target_not_a_rect", "dimension_mismatch",
                "topology_mismatch", "holes_off_plate",
            }):
                continue
            if name == "bend_l_profile" and ("bend_geometry" not in codes):
                continue
            out = operator(current, ocr_text, tol=tol_mm) if name == "dimension_match" else operator(current, ocr_text)
            if out is not None:
                current = out
                # Normalize holes so centers stay inside plate; disable if it would reset dim repair.
                normalized, _ = normalize_holes_in_plate(current)
                if normalized.get("entities") and current.get("entities") and len(normalized["entities"]) == len(current["entities"]):
                    current = normalized
                parsed = parse_sketch_ir(current)
                if parsed.ir:
                    current = parsed.ir.model_dump()
                repaired = True
                break
        if not repaired:
            break

    # `.get`, not `[...]`: an IR that needed no repair reaches here exactly as it came
    # in, and a hand-built one need not carry a metadata key at all (KeyError, 2026-09-12).
    if isinstance(current.get("metadata"), dict):
        current["metadata"]["cad_j_repair"] = {"rounds": max_rounds, "status": "completed"}
    return current


def repair_operators_available() -> list[dict[str, str]]:
    return [
        {"name": name, "description": fn.__doc__ or ""}
        for name, fn in _REPAIR_OPERATORS
    ]
