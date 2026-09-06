"""Synthesize SketchIR from constraint graph (Pipeline A — no VLM).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from factory_kernel.constraint_graph import ConstraintGraph
from factory_kernel.dimension_binding import ExtentBinding
from factory_kernel.ink_holes import InkHoles
from factory_kernel.hole_pattern import parse_hole_pattern, solve_hole_centers
from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions
from factory_kernel.verify import build_shaft_ir_from_ocr

_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_TOP_SIZE = re.compile(
    r"(?:上部|上口|top|inlet)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_BOTTOM_SIZE = re.compile(
    r"(?:下部|下口|bottom|outlet)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_FORM_HEIGHT = re.compile(
    r"(?:全高|高さ|height|H)\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_TRAY_BASE = re.compile(
    r"(?:底|底面|bottom|base)\D{0,24}(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_WALL_HEIGHT = re.compile(
    r"(?:立上り|壁高|wall\s*height|flange\s*height)\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _units_from_graph(graph: ConstraintGraph) -> str:
    units = [n.unit for n in graph.nodes if n.unit]
    if units and sum(1 for u in units if u == "in") > sum(1 for u in units if u == "mm"):
        return "in"
    return "mm"


_HOLE_MARK_AFTER_WXH = re.compile(r"^\s*[-－]?\s*[øØΦφのM]")
#: A THIRD dimension term after the pair — ``57 x 50 x 180`` is a length of stock, not a
#: plate. Measured on normaldrawing_1 (2026-09-05): the sheet says ``1150`` for its width
#: and this matcher returned 57 x 50 from a section callout beside it, at rank
#: ``ocr_callout``, giving a 95 % extent error. The `l` is deliberate: OCR reads the 1 of
#: ``180`` as a letter often enough that requiring a digit would miss the case that bit us,
#: and ``メ`` because Japanese OCR reads the second ``×`` of ``16x20x2`` as that katakana —
#: measured on normaldrawing_2, where ``I6x 20メ2`` slipped a digits-only guard.
_THIRD_TERM_AFTER_WXH = re.compile(r"^\s*[xX×メ*]\s*[\dlI]")
#: A COUNT or SECTION mark before the pair — ``2-口101.6×370`` is two lengths of box
#: section. Measured on complex_drawing_2: 101.6 x 370 for a 600 x 480 part (79 % error).
#: ``口``/``□``/``L``/``C``/``H`` are the JIS section symbols; ``n-`` is a quantity.
_SECTION_MARK_BEFORE_WXH = re.compile(r"(?:\d\s*[-－]\s*)?[口□ロ]\s*$|\d\s*[-－]\s*$")


def _wxh_callout(ocr_text: str) -> tuple[float, float] | None:
    """The first printed ``W×H`` that is an OUTLINE statement.

    A ``W x H`` on a drawing is only the OUTLINE when nothing around it says otherwise, and
    three things do. Each guard below is a measured failure, not a precaution:

    * ``2x3-φ6`` is a hole grid, and ``_RE_WXH`` matches its ``2x3`` — a sheet whose first
      ``x`` was a grid callout became a 2 x 3 mm plate.
    * ``57 x 50 x 180`` is a length of stock. On ``normaldrawing_1`` this returned 57 x 50
      for an 1150 x 600 part — a **95 %** extent error at rank ``ocr_callout``, while the
      sheet's own ``1150`` sat in the same text.
    * ``2-口101.6x370`` is two lengths of box section. On ``complex_drawing_2`` it returned
      101.6 x 370 for a 600 x 480 part — **79 %**.

    Rejecting is the honest outcome: with no outline statement the caller falls through to
    the positioned reading, which knows WHERE on the page a number sits.
    """
    found = _wxh_callout_span(ocr_text)
    return (found[0], found[1]) if found is not None else None


def _wxh_callout_span(ocr_text: str) -> tuple[float, float, int, int] | None:
    """``_wxh_callout`` plus WHERE it matched, so the caller can read the words around it."""
    text = ocr_text or ""
    for m in _RE_WXH.finditer(text):
        after = text[m.end():m.end() + 4]
        if _HOLE_MARK_AFTER_WXH.match(after):
            continue
        if _THIRD_TERM_AFTER_WXH.match(after):
            continue
        if _SECTION_MARK_BEFORE_WXH.search(text[max(0, m.start() - 6):m.start()]):
            continue
        w, h = float(m.group(1)), float(m.group(2))
        if w > 0 and h > 0:
            return w, h, m.start(), m.end()
    return None


@dataclass(frozen=True)
class PlateDims:
    w: float
    h: float
    thickness: float
    synthetic_thickness: bool
    w_source: str
    h_source: str
    #: ``sheet_gauge`` (a t= / material gauge from the text), ``ink_span`` / ``cv`` (the
    #: side view's depth, bound or measured), ``estimate`` (nothing read; a preview value).
    t_source: str = "sheet_gauge"
    #: ``(gauge, side_view)`` when the text's gauge and the drawn depth disagree.
    thickness_conflict: tuple[float, float] | None = None


def _with_depth(dims: PlateDims, positioned: ExtentBinding | None) -> PlateDims:
    """The side view's depth is the part's thickness. A ``t=`` gauge that disagrees
    with it is recorded for review — a block's stock gauge and its machined thickness
    are two different numbers, and the drawing of the part is the one being quoted."""
    depth = positioned.depth if positioned is not None else None
    if depth is None or depth.value <= 0:
        return dims
    conflict = None
    if not dims.synthetic_thickness and abs(dims.thickness - depth.value) > 0.10 * max(dims.thickness, depth.value):
        conflict = (float(dims.thickness), float(depth.value))
    return PlateDims(
        dims.w, dims.h, float(depth.value), False, dims.w_source, dims.h_source,
        t_source=depth.source, thickness_conflict=conflict,
    )


#: A callout and a positioned reading that differ by more than this FACTOR are not two
#: readings of one outline — one of them is measuring something else on the sheet. Shared
#: with ``dimension_binding.GROSS_SCALE_FACTOR``, which draws the same line for the same
#: reason: ordinary disagreement is a rounded value, this is a category error.
_CALLOUT_GROSS = 2.0


def _positioned_contradicts(
    positioned: "ExtentBinding | None", wxh: tuple[float, float]
) -> bool:
    """Does the outline's own dimension band disagree with this callout grossly?

    A ``φ10`` or a ``t=6`` SAYS what it dimensions. A ``57×40`` does not: reading it as the
    outline is an inference from the ``x``, and nothing in the text supports it. A
    positioned reading, by contrast, is bound to the outline's own dimension band by
    construction — it is geometry, not a pattern match.

    So when the two disagree by more than a factor, the callout is describing something
    else. Measured on normaldrawing_1 (2026-09-06, production OCR): the callout is the
    handwritten stock note ``L 57×40`` at 51 × 40 (95.6 % error) while the bands give
    1150 × 550 — exactly what the sheet states — a ratio of 22.
    """
    if positioned is None:
        return False
    long_callout = max(float(v) for v in wxh)
    bound = [
        float(axis.value)
        for axis in (positioned.width, positioned.height)
        if axis is not None and float(axis.value) > 0
    ]
    if not bound or long_callout <= 0:
        return False
    long_bound = max(bound)
    return max(long_bound / long_callout, long_callout / long_bound) > _CALLOUT_GROSS


#: The company an OUTLINE statement keeps. A ``W×H`` that states the part's outline sits
#: with a label, a material or a gauge — ``PLATE 120 x 80 t=6``, ``材質 SUS304 t6 495 x 660
#: 数量 1``. A stock note in the margin sits with nothing: measured on normaldrawing_1
#: (2026-09-06, production OCR) the surviving callout's neighbourhood is
#: ``50 - ’ - 51×40 --``, and the ``L`` that would have marked it as angle stock did not
#: survive the scan, so no section-mark guard can catch it.
_OUTLINE_CONTEXT = re.compile(
    r"PLATE|SHEET|BASE|板|材質|材料|外形|寸法|数量|QTY|"
    r"SUS|SPHC|SPCC|SECC|SGCC|SS\d|SPH|AL\d|A\d{4}|"
    r"t\s*=\s*\d|\bt\d|\d\s*t\b",
    re.IGNORECASE,
)
#: How far either side of the callout counts as "around it".
_CONTEXT_WINDOW = 40


def _wxh_has_outline_context(text: str, start: int, end: int) -> bool:
    """Do the words around this ``W×H`` say it is the outline?"""
    window = (text or "")[max(0, start - _CONTEXT_WINDOW):end + _CONTEXT_WINDOW]
    return bool(_OUTLINE_CONTEXT.search(window))


def _plate_dims(
    graph: ConstraintGraph,
    ocr_text: str,
    positioned: ExtentBinding | None = None,
    sheet_gauge: float | None = None,
) -> PlateDims | None:
    """Resolve plate width, height, thickness from OCR + constraint graph.

    Each axis records HOW its number was obtained, because the paths are not the same
    kind of evidence and the resolver has to be able to tell them apart:

    * an explicit ``W×H`` callout in the OCR text is a printed statement of the outline
      (``ocr_callout``);
    * a number that sits in the outline's dimension band on the page — above/below it
      for the width, beside it for the height — is a positioned reading
      (``ocr_positioned``, ``dimension_binding``);
    * the fallback takes the two LARGEST linears on the sheet and assumes they are the
      outline (``extent_guess``). That assumption is exactly what put 991 x 911 on a
      495 x 660 part — the two largest numbers were somewhere else on the drawing.
    """
    # A gauge read from the title block outranks the page text, because it was read
    # from where a gauge is written. It arrives as a VALUE and not as text appended
    # to `ocr_text`: measured 2026-09-06, appending `t=3.2` put a `t=` inside the
    # 40-character window `_wxh_has_outline_context` reads, which handed a stock-note
    # callout the outline context it does not have and undid the fix above.
    gauge = sheet_gauge if sheet_gauge is not None else harvest_sheet_thickness(ocr_text or "")
    found = _wxh_callout_span(ocr_text)
    wxh = (found[0], found[1]) if found is not None else None
    # A callout used to RETURN here, so the positioned binding below was consulted only
    # when no W×H existed anywhere in the text. That is not a comparison of evidence, it
    # is a race the callout always won — and better OCR, which reads more of a sheet's
    # handwritten stock notes, made it worse: on normaldrawing_1 a stock note read as
    # 51 × 40 beat the bands' 1150 × 550, the sheet's own statement of its outline
    # (95.6 % error against 8.3 %).
    #
    # The callout still wins when it reads like an outline statement — a label, a material,
    # a gauge beside it. What it no longer does is win on the strength of being a callout
    # while contradicting, by more than a factor, the numbers found in the outline's own
    # dimension bands. `ocr_callout` outranks `ocr_positioned` for a φ or a t= because
    # those SAY what they dimension; an unaccompanied W×H says only that two numbers had
    # an `x` between them.
    if (
        found is not None
        and not _wxh_has_outline_context(ocr_text or "", found[2], found[3])
        and _positioned_contradicts(positioned, (found[0], found[1]))
    ):
        wxh = None
    if wxh is not None:
        w, h = wxh
        # Prefer title-block gauge; never use 10% of outline as "thickness" when
        # that yields a near-cube (e.g. 490×340 → t=34).
        graph_t = graph.thickness()
        if gauge is not None:
            thickness = gauge
        elif graph_t is not None and 0.2 <= float(graph_t) <= 50.0:
            thickness = float(graph_t)
        else:
            thickness = min(max(min(w, h) * 0.02, 1.0), 12.0)
        return _with_depth(
            PlateDims(w, h, thickness, gauge is None and graph_t is None, "ocr_callout", "ocr_callout"),
            positioned,
        )

    thickness = gauge if gauge is not None else graph.thickness()
    linears = graph.linear_values()
    if thickness is not None:
        linears = [v for v in linears if abs(v - float(thickness)) > 0.01]
        if float(thickness) > 50.0:
            thickness = gauge

    w = h = None
    w_source = h_source = "extent_guess"
    if positioned is not None:
        if positioned.width is not None:
            w, w_source = positioned.width.value, positioned.width.source
        if positioned.height is not None:
            h, h_source = positioned.height.value, positioned.height.source
    remaining = [v for v in linears if v not in (w, h)]
    if w is None and remaining:
        w = remaining.pop(0)
    if h is None and remaining:
        h = remaining.pop(0)
    if w is None or h is None:
        return None
    if thickness is None or float(thickness) > 50.0:
        thickness = gauge if gauge is not None else min(max(min(w, h) * 0.02, 1.0), 12.0)
    return _with_depth(
        PlateDims(w, h, float(thickness), gauge is None and graph.thickness() is None, w_source, h_source),
        positioned,
    )


def _plate_ir_from_graph(
    graph: ConstraintGraph,
    ocr_text: str,
    positioned: ExtentBinding | None = None,
    ink_holes: InkHoles | None = None,
    sheet_gauge: float | None = None,
) -> dict[str, Any] | None:
    dims = _plate_dims(graph, ocr_text, positioned, sheet_gauge=sheet_gauge)
    if dims is None:
        return None
    w, h, thickness, synthetic_thickness = dims.w, dims.h, dims.thickness, dims.synthetic_thickness

    features: list[dict[str, Any]] = []
    clarify: list[dict[str, str]] = []
    hole_meta: dict[str, Any] = {}
    pattern = parse_hole_pattern(ocr_text)
    centers, unresolved = solve_hole_centers(pattern, width=w, height=h)
    if centers and pattern.diameter:
        features = [
            {
                "kind": "hole",
                "id": f"h{i + 1}",
                "center": [cx, cy],
                "diameter": pattern.diameter,
            }
            for i, (cx, cy) in enumerate(centers)
        ]
        if ink_holes is not None and ink_holes.features and len(ink_holes.features) != len(centers):
            hole_meta = {"ink_holes": ink_holes.to_dict(), "placed_from": "callout_pattern",
                         "ink_disagrees": f"ink={len(ink_holes.features)} pattern={len(centers)}"}
    elif ink_holes is not None and ink_holes.features:
        # The sheet DREW the holes rather than tabulating them: positions from the ink at
        # the dimension lines' scale (source cv), diameters from the printed φ where the
        # ink agrees with it. Inside the outline by construction (ink_holes checks).
        features = [
            {k: v for k, v in f.items() if k in ("kind", "id", "center", "diameter")}
            for f in ink_holes.features
        ]
        hole_meta = {"ink_holes": ink_holes.to_dict(), "placed_from": "ink"}
        if any(n.startswith("count_mismatch") for n in ink_holes.notes):
            clarify.append(
                {
                    "code": "hole_count_mismatch_note",
                    "message_en": (
                        f"The drawing shows {len(features)} hole(s) but the callout says "
                        f"{ink_holes.callout_count}. Confirm the hole count."
                    ),
                    "message_ja": (
                        f"図面上の穴は{len(features)}個ですが、注記は{ink_holes.callout_count}個です。穴数を確認してください。"
                    ),
                }
            )
    elif graph.expected_hole_count:
        clarify.append(
            {
                "code": "hole_pattern_unresolved",
                "message_en": "Hole count is known but pitch/offset evidence is incomplete.",
                "message_ja": "穴数は判明していますが、ピッチ/オフセット根拠が不足しています。",
            }
        )
    if synthetic_thickness:
        clarify.append(
            {
                "code": "synthetic_dimension",
                "message_en": "Sheet thickness was not found; preview thickness is estimated and is not quote-ready.",
                "message_ja": "板厚が見つからないためプレビュー値を推定しました。見積には使用できません。",
            }
        )

    if dims.thickness_conflict is not None:
        gauge_t, side_t = dims.thickness_conflict
        clarify.append(
            {
                "code": "material_thickness_conflict",
                "message_en": (
                    f"The text gives a thickness of {gauge_t:g} mm but the side view is drawn "
                    f"{side_t:g} mm deep; the drawn depth was used. Confirm the thickness."
                ),
                "message_ja": (
                    f"注記の板厚は{gauge_t:g} mmですが、側面図の奥行きは{side_t:g} mmです。"
                    "図面の奥行きを採用しました。板厚を確認してください。"
                ),
            }
        )

    ir: dict[str, Any] = {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h},
        ],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": w, "target": "plate.w", "source": dims.w_source},
            {"type": "linear", "id": "d_h", "value": h, "target": "plate.h", "source": dims.h_source},
        ],
        "features": features,
        "ops": [{"kind": "extrude", "profile": "plate", "height": thickness}],
        "clarify": clarify,
        "metadata": {
            "pipeline_a": True,
            "source": "constraint_graph",
            "hole_pattern_evidence": pattern.evidence,
            "hole_pattern_unresolved": unresolved,
            "fabricated_dimensions": ["thickness"] if synthetic_thickness else [],
            "thickness_source": dims.t_source,
            **({"thickness_conflict": list(dims.thickness_conflict)} if dims.thickness_conflict else {}),
            **({"extent_binding": positioned.to_dict()} if positioned is not None else {}),
            **hole_meta,
        },
    }
    if dims.t_source in ("ink_span", "cv"):
        # The drawn depth travels as a stamped dimension so the resolver keeps it over
        # an unstamped gauge reading (see resolve._thickness_candidates).
        ir["dimensions"].append(
            {"type": "linear", "id": "d_t", "value": thickness, "target": "thickness", "source": dims.t_source}
        )
    if pattern.diameter and features:
        ir["dimensions"].append(
            {
                "type": "diameter",
                "id": "d_hole",
                "value": pattern.diameter,
                "target": features[0]["id"],
                "source": "ocr_callout",
            }
        )
    return ir


def _disk_profile_from_ocr(ocr_text: str) -> tuple[float, list[float], float | None] | None:
    """Largest φ = OD; remaining large φ = concentric rings; small φ = hole size."""
    dims = parse_ocr_dimensions(ocr_text or "")
    diameters = sorted({float(d.value) for d in dims if d.kind == "diameter" and d.value > 0}, reverse=True)
    if not diameters:
        return None
    hole_band = [d for d in diameters if 0.8 <= d <= 50.0]
    profile = [d for d in diameters if d > 50.0]
    # If every φ is ≤50 (small flange), keep the largest as OD and the rest as rings/holes.
    if not profile:
        outer = diameters[0]
        rings = diameters[1:]
        hole_d = min(hole_band) if hole_band and hole_band[0] < outer * 0.4 else None
        if hole_d is not None:
            rings = [r for r in rings if abs(r - hole_d) > 0.05]
        return outer, rings, hole_d
    outer = profile[0]
    rings = profile[1:]
    hole_d = min(hole_band) if hole_band else None
    return outer, rings, hole_d


def _disk_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any] | None:
    """Circular flange / disk: concentric circles + optional PCD bolt holes + bore."""
    profile = _disk_profile_from_ocr(ocr_text)
    if profile is None:
        return None
    outer, rings, hole_d_from_ocr = profile
    gauge = harvest_sheet_thickness(ocr_text or "")
    graph_t = graph.thickness()
    if gauge is not None:
        thickness = float(gauge)
        synthetic_thickness = False
    elif graph_t is not None and 0.2 <= float(graph_t) <= 50.0:
        thickness = float(graph_t)
        synthetic_thickness = False
    else:
        thickness = min(max(outer * 0.02, 0.5), 12.0)
        synthetic_thickness = True

    cx = cy = outer / 2.0
    entities: list[dict[str, Any]] = [
        {"kind": "circle", "id": "disk", "center": [cx, cy], "diameter": outer},
    ]
    dimensions: list[dict[str, Any]] = [
        {"type": "diameter", "id": "d_outer", "value": outer, "target": "outer"},
        {"type": "diameter", "id": "d_disk", "value": outer, "target": "disk"},
    ]
    features: list[dict[str, Any]] = []
    clarify: list[dict[str, str]] = []

    # Split remaining large φ into PCD (mid) vs bore (smallest ring).
    bore_d: float | None = None
    inferred_pcd: float | None = None
    ring_dias: list[float] = []
    if rings:
        if len(rings) >= 2:
            bore_d = min(rings)
            mids = [r for r in rings if r > bore_d + 0.05]
            if mids:
                inferred_pcd = max(mids)
                ring_dias = sorted(set(mids + [bore_d]), reverse=True)
            else:
                ring_dias = list(rings)
        else:
            bore_d = rings[0]
            ring_dias = list(rings)

    ring_targets = ("inner", "core", "ring3", "ring4")
    for i, dia in enumerate(ring_dias[:4]):
        eid = "inner" if i == 0 else ("core" if i == 1 else f"ring{i + 1}")
        entities.append({"kind": "circle", "id": eid, "center": [cx, cy], "diameter": dia})
        dimensions.append(
            {
                "type": "diameter",
                "id": f"d_{eid}",
                "value": dia,
                "target": ring_targets[i] if i < len(ring_targets) else eid,
            }
        )

    if bore_d is not None and bore_d < outer * 0.95:
        features.append(
            {
                "kind": "hole",
                "id": "bore",
                "center": [cx, cy],
                "diameter": bore_d,
            }
        )
        dimensions.append(
            {"type": "diameter", "id": "d_bore", "value": bore_d, "target": "bore"}
        )

    pattern = parse_hole_pattern(ocr_text)
    if pattern.diameter is None and hole_d_from_ocr is not None:
        pattern.diameter = hole_d_from_ocr
    # NxM-φD on flanges is a bolt COUNT (N*M), not a rectangular pitch grid.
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
    if pattern.pcd is None and inferred_pcd is not None and inferred_pcd < outer:
        pattern.pcd = inferred_pcd
        pattern.evidence = list(pattern.evidence) + [f"inferred_pcd:{inferred_pcd}"]
    elif pattern.pcd is None and pattern.count >= 2:
        pattern.pcd = round(outer * 0.8, 3)
        pattern.evidence = list(pattern.evidence) + ["inferred_pcd:0.8od"]
        clarify.append(
            {
                "code": "pcd_inferred",
                "message_en": "Bolt-circle diameter was inferred from the outer diameter — confirm P.C.D.",
                "message_ja": "ボルト円直径を外径から推定しました。P.C.Dを確認してください。",
            }
        )

    centers, unresolved = solve_hole_centers(pattern, width=outer, height=outer)
    bolt_d = pattern.diameter
    if centers and bolt_d:
        for i, (hx, hy) in enumerate(centers):
            features.append(
                {
                    "kind": "hole",
                    "id": f"h{i + 1}",
                    "center": [hx, hy],
                    "diameter": bolt_d,
                }
            )
        dimensions.append(
            {"type": "diameter", "id": "d_hole", "value": bolt_d, "target": features[-1]["id"]}
        )
    elif pattern.count >= 2 or graph.expected_hole_count:
        clarify.append(
            {
                "code": "hole_pattern_unresolved",
                "message_en": "Bolt holes are indicated but P.C.D / size evidence is incomplete.",
                "message_ja": "ボルト穴の指示がありますが、P.C.Dまたは穴径の根拠が不足しています。",
            }
        )
        if unresolved:
            clarify[-1]["message_en"] += f" ({', '.join(unresolved)})"

    if synthetic_thickness:
        clarify.append(
            {
                "code": "synthetic_dimension",
                "message_en": "Sheet thickness was not found; preview thickness is estimated and is not quote-ready.",
                "message_ja": "板厚が見つからないためプレビュー値を推定しました。見積には使用できません。",
            }
        )

    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": entities,
        "dimensions": dimensions,
        "features": features,
        "ops": [{"kind": "extrude", "profile": "disk", "height": thickness}],
        "clarify": clarify,
        "metadata": {
            "pipeline_a": True,
            "source": "constraint_graph",
            "part_family": "disk",
            "hole_pattern_evidence": pattern.evidence,
            "hole_pattern_unresolved": unresolved,
            "fabricated_dimensions": ["thickness"] if synthetic_thickness else [],
        },
    }


def _l_profile_ir_from_graph(graph: ConstraintGraph, bend: dict[str, Any] | None) -> dict[str, Any] | None:
    if not bend:
        linears = graph.linear_values()
        if len(linears) < 2:
            return None
        leg_a, leg_b = linears[0], linears[1]
        thickness = graph.thickness() or (linears[2] if len(linears) >= 3 else 2.0)
        radius = max(thickness, 1.0)
        angle = 90.0
    else:
        leg_a = float(bend.get("leg_a") or 0)
        leg_b = float(bend.get("leg_b") or 0)
        thickness = float(bend.get("thickness") or 2.0)
        radius = float(bend.get("radius") or max(thickness, 1.0))
        angle = float(bend.get("angle_deg") or 90.0)

    if leg_a <= 0 or leg_b <= 0 or thickness <= 0:
        return None

    # L cross-section in XY: wall thickness is encoded in the polygon.
    # Extrude depth is the bracket LENGTH (third axis) — NOT sheet thickness.
    # Extruding by t made paper-thin "wireframe" solids (e.g. 247×77×1.6).
    width = 0.0
    if bend:
        for key in ("width", "extrude", "length", "depth"):
            try:
                cand = float(bend.get(key) or 0)
            except (TypeError, ValueError):
                cand = 0.0
            if cand > 0:
                width = cand
                break
    width_estimated = width <= 0
    if width_estimated:
        # Visible default: ~35% of the shorter leg, at least 20×t / 25mm.
        width = max(min(leg_a, leg_b) * 0.35, thickness * 20.0, 25.0)

    points = [
        [0.0, 0.0],
        [leg_a, 0.0],
        [leg_a, thickness],
        [thickness, thickness],
        [thickness, leg_b],
        [0.0, leg_b],
    ]
    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [{"kind": "polygon", "id": "l_profile", "points": points}],
        "dimensions": [
            {"type": "linear", "id": "leg_a", "value": leg_a, "target": "l_profile"},
            {"type": "linear", "id": "leg_b", "value": leg_b, "target": "l_profile"},
            {"type": "linear", "id": "thickness", "value": thickness, "target": "l_profile.t"},
            {"type": "linear", "id": "width", "value": width, "target": "l_profile.extrude"},
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "l_profile", "height": width},
            {
                "kind": "sheet_bend",
                "profile": "l_profile",
                "angle_deg": angle,
                "radius": radius,
                "axis": "edge_0",
                "thickness": thickness,
                "length": width,
                "leg_a": leg_a,
                "leg_b": leg_b,
            },
        ],
        "clarify": (
            [
                {
                    "code": "synthetic_dimension",
                    "message_en": "Bracket width/depth is missing; preview depth is estimated.",
                    "message_ja": "ブラケット幅/奥行きが不足しているため、プレビュー値を推定しました。",
                }
            ]
            if width_estimated
            else []
        ),
        "metadata": {
            "pipeline_a": True,
            "source": "l_profile_bend",
            "formed_solid": True,
            "sheet_thickness": thickness,
            "extrude_is_bracket_width": True,
            "fabricated_dimensions": ["width"] if width_estimated else [],
        },
    }


def _hopper_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any]:
    top, bottom, height = (
        _RE_TOP_SIZE.search(ocr_text or ""),
        _RE_BOTTOM_SIZE.search(ocr_text or ""),
        _RE_FORM_HEIGHT.search(ocr_text or ""),
    )
    thickness = harvest_sheet_thickness(ocr_text or "") or graph.thickness()
    if not (top and bottom and height and thickness):
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "hopper_constraints_missing",
                    "message_en": "Hopper requires labeled top size, bottom size, height, and sheet thickness.",
                    "message_ja": "ホッパーには上口寸法、下口寸法、高さ、板厚のラベル付き寸法が必要です。",
                }
            ],
            "metadata": {"pipeline_a": True, "part_family": "hopper"},
        }
    tw, td = float(top.group(1)), float(top.group(2))
    bw, bd = float(bottom.group(1)), float(bottom.group(2))
    h, t = float(height.group(1)), float(thickness)
    return {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            {"kind": "rect", "id": "hopper_bottom", "corner": [-bw / 2, -bd / 2], "width": bw, "height": bd},
            {"kind": "rect", "id": "hopper_top", "corner": [-tw / 2, -td / 2], "width": tw, "height": td},
        ],
        "dimensions": [
            {"type": "linear", "id": "bottom_w", "value": bw, "target": "hopper_bottom.w"},
            {"type": "linear", "id": "bottom_d", "value": bd, "target": "hopper_bottom.h"},
            {"type": "linear", "id": "top_w", "value": tw, "target": "hopper_top.w"},
            {"type": "linear", "id": "top_d", "value": td, "target": "hopper_top.h"},
            {"type": "linear", "id": "height", "value": h, "target": "hopper.height"},
            {"type": "linear", "id": "thickness", "value": t, "target": "hopper.t"},
        ],
        "features": [],
        "ops": [{"kind": "loft", "profile": "hopper_bottom", "top_profile": "hopper_top", "height": h, "thickness": t}],
        "clarify": [],
        "metadata": {"pipeline_a": True, "source": "hopper_constraints", "formed_solid": True},
    }


def _tray_ir_from_graph(graph: ConstraintGraph, ocr_text: str) -> dict[str, Any]:
    base, wall = _RE_TRAY_BASE.search(ocr_text or ""), _RE_WALL_HEIGHT.search(ocr_text or "")
    thickness = harvest_sheet_thickness(ocr_text or "") or graph.thickness()
    if not (base and wall and thickness):
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "tray_constraints_missing",
                    "message_en": "Tray requires labeled base size, wall height, and sheet thickness.",
                    "message_ja": "トレイには底面寸法、立上り高さ、板厚のラベル付き寸法が必要です。",
                }
            ],
            "metadata": {"pipeline_a": True, "part_family": "tray"},
        }
    w, d = float(base.group(1)), float(base.group(2))
    wall_h, t = float(wall.group(1)), float(thickness)
    return {
        "units": _units_from_graph(graph),
        "view": "top",
        "entities": [{"kind": "rect", "id": "tray_base", "corner": [0, 0], "width": w, "height": d}],
        "dimensions": [
            {"type": "linear", "id": "base_w", "value": w, "target": "tray_base.w"},
            {"type": "linear", "id": "base_d", "value": d, "target": "tray_base.h"},
            {"type": "linear", "id": "wall_h", "value": wall_h, "target": "tray.wall"},
            {"type": "linear", "id": "thickness", "value": t, "target": "tray.t"},
        ],
        "features": [],
        "ops": [{"kind": "sheet_tray", "profile": "tray_base", "wall_height": wall_h, "thickness": t, "radius": max(t, 1.0)}],
        "clarify": [],
        "metadata": {"pipeline_a": True, "source": "tray_constraints", "formed_solid": True},
    }


def ir_from_constraints(
    graph: ConstraintGraph,
    ocr_text: str,
    *,
    positioned: ExtentBinding | None = None,
    ink_holes: InkHoles | None = None,
    sheet_gauge: float | None = None,
) -> tuple[dict[str, Any] | None, float]:
    """Build SketchIR dict from constraint graph; return (ir, confidence).

    ``positioned`` (``dimension_binding``) is the plate extent read by WHERE the
    numbers sit on the page; plates use it before the largest-linears guess.
    ``ink_holes`` (``ink_holes``) are the holes the sheet drew, at the scale the
    dimension lines gave; plates use them when the text cannot place the pattern.
    """
    family = graph.part_family
    bend_meta = graph.metadata.get("bend")

    if family == "multi_part_sheet":
        return {
            "units": _units_from_graph(graph),
            "view": "unknown",
            "entities": [],
            "clarify": [
                {
                    "code": "multi_part_drawing",
                    "message_en": "Multiple parts on one sheet — select which part to generate.",
                    "message_ja": "1枚に複数部品があります — 生成する部品を選択してください。",
                }
            ],
            "metadata": {"pipeline_a": True, "confidence": graph.confidence},
        }, graph.confidence

    if family == "shaft":
        ir = build_shaft_ir_from_ocr(ocr_text, units=_units_from_graph(graph))
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.5

    if family in ("sheet_metal_bend", "l_profile"):
        ir = _l_profile_ir_from_graph(graph, bend_meta if isinstance(bend_meta, dict) else None)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.6

    if family == "hopper":
        ir = _hopper_ir_from_graph(graph, ocr_text)
        ir.setdefault("metadata", {})["confidence"] = graph.confidence
        return ir, graph.confidence

    if family == "tray":
        ir = _tray_ir_from_graph(graph, ocr_text)
        ir.setdefault("metadata", {})["confidence"] = graph.confidence
        return ir, graph.confidence

    if family in ("disk", "flange"):
        ir = _disk_ir_from_graph(graph, ocr_text)
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence
        return None, graph.confidence * 0.5

    if family in ("plate", "unknown"):
        # Diameter-only drawings misclassified as plate still get a disk attempt.
        if family == "unknown" or not _plate_dims(graph, ocr_text):
            disk = _disk_ir_from_graph(graph, ocr_text)
            if disk and len(disk.get("entities") or []) >= 1:
                disk.setdefault("metadata", {})
                disk["metadata"]["pipeline_a"] = True
                disk["metadata"]["confidence"] = graph.confidence
                return disk, graph.confidence
        ir = _plate_ir_from_graph(
            graph, ocr_text, positioned, ink_holes, sheet_gauge=sheet_gauge
        )
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence

    return None, graph.confidence
