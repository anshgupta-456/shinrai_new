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
    #: The labelled ``(w, h)`` as the text wrote it, when the drawing showed it the
    #: other way round and the pair was transposed to match. ``None`` when not.
    oriented_by_drawing: tuple[float, float] | None = None


#: A LABELLED overall. "Total Width: 1394 mm" says what it dimensions, exactly as `φ10`
#: and `t=6` do, and is therefore stronger evidence than an `A x B` pair (which says only
#: that two numbers had an `x` between them) and far stronger than the largest linears.
#:
#: MEASURED 2026-09-11 on 407-260624-1798-HX-CAD-407, a flat 1394 x 654 x 4t blank:
#:   raw ingest OCR  -> 3781 x 1394  (3781 is the DRAWING NUMBER, read as a width)
#:   positioned band -> 740 x 654    (740 is the lower-left SECTION, not the outline)
#:   the doc lane    -> "**Total Width:** 1394 mm" / "**Total Height:** 654 mm"
#: The sheet's own statement of its outline was sitting in the text, in words, and no
#: reader in the product looked for it.
_OVERALL_W = re.compile(
    r"(?:total|overall)\s*(?:width|length)\W{0,10}(\d+(?:\.\d+)?)\s*(?:mm)?"
    r"|全幅\W{0,10}(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_OVERALL_H = re.compile(
    r"(?:total|overall)\s*height\W{0,10}(\d+(?:\.\d+)?)\s*(?:mm)?"
    r"|全高\W{0,10}(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def labelled_overall(text: str) -> tuple[float, float] | None:
    """``(width, height)`` when the text LABELS both, else ``None``.

    Both or neither: one labelled side plus one guessed side is a mixed-evidence outline,
    and the guessed half is exactly the half that has been wrong.
    """
    def _one(pattern: "re.Pattern[str]") -> float | None:
        m = pattern.search(text or "")
        if not m:
            return None
        raw = next((g for g in m.groups() if g), None)
        try:
            v = float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None
        # An outline is not 3 mm and not 20 metres.
        return v if v is not None and 5.0 <= v <= 20000.0 else None

    w, h = _one(_OVERALL_W), _one(_OVERALL_H)
    if w is None or h is None:
        return None
    return w, h


_MARGIN = re.compile(
    r"(?:top|bottom|left|right|end|edge)?\s*margin\W{0,4}(\d+(?:\.\d+)?)"
    r"|(?:端|縁)\s*(?:距離|マージン)\W{0,4}(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
#: A centre-to-centre pitch. Three things had to widen, each MEASURED on a real sheet:
#: the QUALIFIER before the number (`**Center-to-Center Vertical Spacing:** 65 mm` is
#: 21 characters of it, and a 14-character window read none); the word itself (the doc
#: lane writes `**Vertical Spacing:**`, never the phrase `centre to centre`, so
#: RK01-00-002 stated its 65 mm hole pitch and the reader saw no pitch at all and fell
#: back to a default margin); and the gap AFTER the word, which on a nested markdown
#: list crosses a newline before reaching the number.
#:
#: The axis word usually sits BEFORE the label -- "Vertical Spacing" -- so the window
#: in front of it is captured too, and `pitch_for_axis` reads both halves as one
#: qualifier. Everything between label and number is non-digit by construction, so a
#: qualifier. The gap after the label stays on ONE line and holds no digit: widening
#: it to reach a number on the NEXT line read `**Vertical Spacing:** / * Top Ø6 to
#: Center M5: 65 mm` as a pitch of SIX -- the first digit it reached was the one in
#: `Ø6`. A pitch the reader cannot see adjacent to its own label is a pitch it does
#: not know, and `midline_default` says so honestly (2026-09-11).
_PITCH_CTC = re.compile(
    r"([^\d\n]{0,24})"
    r"(?:(?:centre|center)[\s-]*to[\s-]*(?:centre|center)|spacing|pitch"
    r"|ピッチ|中心間|間隔)"
    r"([^\d\n]{0,26})"
    r"(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
#: Which AXIS a pitch belongs to. A sheet may state BOTH — RK01-00-002 gives 65 mm
#: vertical and 8 mm horizontal — and taking whichever matched first put a row of holes
#: on a spacing from the other direction.
_AXIS_VERTICAL = re.compile(r"vertical|縦|上下", re.IGNORECASE)
_AXIS_HORIZONTAL = re.compile(r"horizontal|横|左右", re.IGNORECASE)


def _pitches_with_qualifiers(text: str) -> list[tuple[str, float]]:
    """Each centre-to-centre match as ``(qualifier, value)``.

    The value is the LAST group of whichever alternative matched. Taking the first
    non-empty group -- what the generic `_all_values` does -- takes the QUALIFIER.
    """
    found: list[tuple[str, float]] = []
    for m in _PITCH_CTC.finditer(text or ""):
        groups = [g for g in m.groups() if g is not None]
        if len(groups) < 2:
            continue
        qualifier, raw_value = "".join(groups[:-1]), groups[-1]
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if value > 0:
            found.append((qualifier or "", value))
    return found


def pitch_for_axis(text: str, along_x: bool) -> float | None:
    """The centre-to-centre pitch for the axis a row runs along, or ``None``.

    An UNqualified pitch serves either axis; a qualified one serves only its own, so a
    horizontal spacing can never be applied to a vertical row.
    """
    found = _pitches_with_qualifiers(text)
    if not found:
        return None
    want = _AXIS_HORIZONTAL if along_x else _AXIS_VERTICAL
    other = _AXIS_VERTICAL if along_x else _AXIS_HORIZONTAL
    for qualifier, value in found:
        if want.search(qualifier):
            return value
    for qualifier, value in found:
        if not other.search(qualifier):
            return value
    return None


def _pitch_values(text: str) -> list[float]:
    """Every centre-to-centre VALUE in the text, ignoring the qualifier before it."""
    return [value for _, value in _pitches_with_qualifiers(text)]


def _all_values(pattern: "re.Pattern[str]", text: str) -> list[float]:
    out: list[float] = []
    for m in pattern.finditer(text or ""):
        raw = next((g for g in m.groups() if g), None)
        try:
            value = float(raw) if raw is not None else None
        except (TypeError, ValueError):
            continue
        if value is not None and value > 0:
            out.append(value)
    return out


def _margin_pitch_chain(text: str, span: float) -> list[float] | None:
    """Feature positions along ``span`` when margins + pitch ACCOUNT for it, else None.

    ``margin_a + (n-1)*pitch + margin_b == span`` for an integer n >= 2 is a statement the
    drawing made, and it locates every feature in the row. It is the same relation
    `solve_hole_centers` already uses for pitch/offset hole patterns, so nothing new is
    being assumed about the part — only that a chain which balances is a chain.

    MEASURED 2026-09-11 on 162-260701-940-BIN-162-CAD-162: Top Margin 25 +
    Centre-to-Centre 100 + Bottom Margin 25 = 150 = the overall height, which says TWO
    slots, at 25 and 125.

    Anything that does not balance returns ``None``. A position that does not add up is
    exactly the kind of number that puts a cut where nobody drew one.
    """
    if span <= 0:
        return None
    margins = _all_values(_MARGIN, text)
    # NOT `_all_values`: `_PITCH_CTC` captures a QUALIFIER group before its value, and the
    # generic extractor takes the first non-empty group -- which is the qualifier text.
    # That parsed as nothing, emptied the pitch list, and silently downgraded a chain
    # the drawing DID state to the weaker `pitch_centred` guess (2026-09-11).
    pitches = _pitch_values(text)
    if not margins or not pitches:
        return None
    # WHICH margins may be used together. A sheet stating ONE margin uses it at both
    # ends; a sheet stating two different ones means BOTH, one at each end. Searching
    # every combination instead manufactures a balance: given 25 and 40 it picks 25 + 25
    # and 'locates' features the drawing never put there.
    distinct = sorted(set(margins))
    if len(distinct) == 1:
        pairs = [(distinct[0], distinct[0])]
    else:
        pairs = [(a, b) for a in distinct for b in distinct if a != b]
    for pitch in pitches:
        if pitch <= 0 or pitch >= span:
            continue
        for first, last in pairs:
            remaining = span - first - last
            if remaining <= 0:
                continue
            steps = remaining / pitch
            n = round(steps)
            if n < 1 or abs(steps - n) > 0.02:
                continue
            positions = [first + pitch * i for i in range(n + 1)]
            if positions[0] < 0 or positions[-1] > span:
                continue
            return [round(p, 3) for p in positions]
    return None


def _row_positions(
    ocr_text: str, span: float, count: int, feature_len: float, *, along_x: bool
) -> tuple[list[float], bool, str]:
    """``(positions, located, how)`` for ``count`` features spaced along ``span``.

    The ladder is the same one the slots use, and for the same reason: a position is
    either stated by the drawing or laid out by us, and the two must never look alike.

      * margins + pitch that BALANCE the span  -> located, `margin_pitch_chain`
      * a centre-to-centre pitch alone         -> symmetric about the centre, `pitch_centred`
      * nothing                                -> an even row, `midline_default`
    """
    chain = _margin_pitch_chain(ocr_text or "", span)
    if chain is not None and len(chain) == count:
        return chain, True, "margin_pitch_chain"
    pitch = pitch_for_axis(ocr_text or "", along_x)
    if pitch is not None and 0 < pitch < span and count >= 2:
        # n features on a centre-to-centre pitch, centred as a group.
        total = pitch * (count - 1)
        if total < span:
            start = (span - total) / 2.0
            return [start + pitch * i for i in range(count)], False, "pitch_centred"
    if count == 1:
        return [span / 2.0], False, "midline_default"
    margin = max(feature_len, span * 0.08)
    usable = span - 2 * margin
    if usable <= 0:
        return [span / 2.0] * count, False, "midline_default"
    step = usable / (count - 1)
    return [margin + step * i for i in range(count)], False, "midline_default"


def _holes_from_several_callouts(
    groups: list[Any], ocr_text: str, w: float, h: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every callout's holes as ONE row along the part's long axis.

    WHAT IS READ and WHAT IS NOT. The count and the size of each group come from the
    drawing. The POSITIONS do not: a pitch stated on the sheet belongs to ONE group of
    holes, and applying it to a row that mixes groups would place every hole on evidence
    that was never about it. So this lays the holes out and says so -- the provenance is
    `callout_layout`, weaker than `pitch_centred` and far weaker than `read`.

    The alternative was to emit only the first group, which is what happened before: the
    part came out with half its holes and an error telling the operator to trace the
    rest. A hole in roughly the right place, marked as placed rather than read, is
    something an operator can correct; a hole that is not there has to be noticed first.
    """
    holes: list[tuple[float, str]] = []
    for group in groups:
        for _ in range(int(group.count)):
            holes.append((float(group.diameter), str(group.kind)))
    if not holes:
        return [], {}
    widest = max(dia for dia, _kind in holes)
    if widest <= 0 or widest >= min(w, h):
        return [], {}

    along_x = w >= h
    span, across = (w, h) if along_x else (h, w)
    # Deliberately NOT `_row_positions`: that reads a pitch, and no pitch on the sheet
    # describes this mixed row. An even lay-out over the span is an admitted guess.
    step = span / float(len(holes) + 1)
    features: list[dict[str, Any]] = []
    for index, (dia, kind) in enumerate(holes, start=1):
        pos = step * index
        cx, cy = (pos, across / 2.0) if along_x else (across / 2.0, pos)
        if not (0 < cx < w and 0 < cy < h):
            continue
        feature: dict[str, Any] = {
            "kind": "hole",
            "id": "h%d" % index,
            "center": [round(cx, 3), round(cy, 3)],
            "diameter": dia,
            "position_source": "callout_layout",
        }
        if kind == "thread":
            # A tapped M5 is drilled 4.2 and a clearance M5 is 5.5. The drawing states
            # neither, so the nominal is used and the reader says where it came from.
            feature["diameter_source"] = "thread_nominal"
        features.append(feature)
    if not features:
        return [], {}
    return features, {
        "holes_placed_from": "callout_layout",
        "hole_callout_count": len(holes),
        "hole_callout_groups": [
            {"count": int(g.count), "diameter": float(g.diameter),
             "kind": str(g.kind), "evidence": str(g.evidence)}
            for g in groups
        ],
    }


def _holes_from_callouts(
    ocr_text: str, w: float, h: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Hole features from the sheet's own callouts, positioned as well as the text allows.

    The degraded lane used to place exactly ONE hole, dead centre, whatever the drawing
    said. MEASURED 2026-09-11 on RK01-00-002 — a 38 x 80 plate calling out `2-Ø6` and
    `2-M5用皿モミ`, four holes in total, with 65 mm centre-to-centre stated — it shipped a
    single Ø6 in the middle and told the operator twelve were missing.

    Size and count come from the callout; position from the strongest thing the sheet
    states, recorded in ``position_source`` so a laid-out hole never reads as a located
    one.
    """
    if w <= 0 or h <= 0:
        return [], {}

    # A sheet may call out more than one kind of hole. RK01-00-002 states `2-Ø6` AND
    # `2-M5用皿モミ` -- four holes -- and a reader holding a single pattern emitted two and
    # reported the other two as missing geometry the operator had to trace by hand.
    from factory_kernel.hole_pattern import parse_counted_hole_callouts

    groups = parse_counted_hole_callouts(ocr_text or "")
    if len(groups) > 1:
        return _holes_from_several_callouts(groups, ocr_text, w, h)

    pattern = parse_hole_pattern(ocr_text or "")
    if not pattern.diameter:
        return [], {}
    dia = float(pattern.diameter)
    if dia <= 0 or dia >= min(w, h):
        return [], {}
    # A size note (`穴は 13φ`) carries no n-. Place one bore so a plate that
    # states its holes does not ship none; a counted callout still owns N.
    n = int(pattern.count) if pattern.count >= 1 else 1
    along_x = w >= h
    span, across = (w, h) if along_x else (h, w)
    positions, located, how = _row_positions(
        ocr_text, span, n, dia, along_x=along_x
    )
    features: list[dict[str, Any]] = []
    for index, pos in enumerate(positions, start=1):
        cx, cy = (pos, across / 2.0) if along_x else (across / 2.0, pos)
        if not (0 < cx < w and 0 < cy < h):
            continue
        features.append({
            "kind": "hole",
            "id": f"h{index}",
            "center": [round(cx, 3), round(cy, 3)],
            "diameter": dia,
            # A chain locates the row ALONG one axis; the other coordinate is the part's
            # centre, which nothing on the sheet said. `margin_pitch_chain` names exactly
            # that -- it was stamped `read`, the strongest source there is (audit
            # 2026-09-24, B4).
            "position_source": "margin_pitch_chain" if located else how,
        })
    if not features:
        return [], {}
    return features, {"holes_placed_from": how, "hole_callout_count": len(features)}


#: Where ONE slot sits, when the doc lane labels it: `Slot Vertical Position: 30.0 (from
#: bottom edge)`. An offset from a named edge locates that axis; the other is centred,
#: which is a layout, and the feature says so. MEASURED 2026-09-12 on
#: 590-260625-9253-MH -- the only statement of the slot's position on the sheet.
_SLOT_EDGE_OFFSET = re.compile(
    r"slot\s*(vertical|horizontal)\s*position\W{0,6}(\d+(?:[.,．，]\d+)?)\s*(?:mm)?"
    r"\s*\(?\s*from\s*(?:the\s*)?(bottom|top|left|right)",
    re.IGNORECASE,
)


def _slot_edge_offset(text: str) -> tuple[str, float, str] | None:
    """``(axis, value, edge)`` -- ``("y", 30.0, "bottom")`` -- or ``None``."""
    m = _SLOT_EDGE_OFFSET.search(text or "")
    if not m:
        return None
    try:
        value = float(m.group(2).replace(",", ".").replace("，", ".").replace("．", "."))
    except (TypeError, ValueError):
        return None
    axis = "y" if m.group(1).lower() == "vertical" else "x"
    return axis, value, m.group(3).lower()


def _slots_from_callouts(
    ocr_text: str, w: float, h: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Slot features from the sheet's own callouts, laid out on the centreline.

    Returns ``([], {})`` when the text states no slot, when the plate has no usable
    extent, or when the slot the text states cannot fit inside it — a cut larger than
    the part is a misreading, not a feature.

    The slots are spaced evenly along the LONGER axis and centred across the shorter
    one, because that is where a row of slots goes when a drawing does not say
    otherwise. Every one records HOW it was placed in ``position_source`` so nothing
    downstream mistakes a placed slot for a located one.
    """
    from factory_kernel.hole_pattern import parse_slot_callouts

    callouts = parse_slot_callouts(ocr_text or "")
    if not callouts or w <= 0 or h <= 0:
        return [], {}
    # ONE slot size described three ways is one slot size. MEASURED 2026-09-11: the doc
    # lane wrote `長穴 (10x20)`, `**Slot Dimensions:** 10 x 20 mm` and `slot 10x20` for
    # the same feature, and three slots were cut on top of each other at one point.
    deduped: dict[tuple[float, float], Any] = {}
    for callout in callouts:
        key = (callout.width, callout.length)
        if key not in deduped or callout.count > deduped[key].count:
            deduped[key] = callout
    callouts = list(deduped.values())

    along_x = w >= h
    span = w if along_x else h
    across = h if along_x else w

    # TRUE positions, when the sheet's own chain accounts for the span. A drawing that
    # states a margin at each end and a centre-to-centre pitch has fully located its
    # features, and
    #     margin_a + (n-1)*pitch + margin_b == span
    # is an equation, not a guess — the same relation `solve_hole_centers` already uses
    # for pitch/offset hole patterns. MEASURED 2026-09-11 on
    # 162-260701-940-BIN-162-CAD-162: Top Margin 25 + Centre-to-Centre 100 + Bottom
    # Margin 25 = 150 = the overall height, which says TWO slots, at 25 and 125.
    chain = _margin_pitch_chain(ocr_text or "", span)
    pitch = pitch_for_axis(ocr_text or "", along_x)
    if chain is not None:
        located, positions, placement = True, chain, "margin_pitch_chain"
    elif pitch is not None and 0 < pitch < span:
        # A CENTRE-TO-CENTRE distance cannot exist for a single feature, so the sheet
        # has at least two — and with nothing saying where the pair sits, symmetric
        # about the centre is the only placement the pitch alone supports. Marked
        # `pitch_centred`, never `read`: the SPACING is the drawing's, the centring
        # is ours.
        positions = [span / 2.0 - pitch / 2.0, span / 2.0 + pitch / 2.0]
        located, placement = False, "pitch_centred"
    else:
        located, positions, placement = False, [], "midline_default"

    # ONE slot, and the sheet says how far from one edge it sits. That axis is read;
    # the other is centred -- a layout -- so the placement stays `midline_default` and
    # the note that the operator must confirm the position stays with it.
    fixed: dict[str, float] = {}
    edge = _slot_edge_offset(ocr_text or "")
    if edge is not None and not positions and sum(c.count for c in callouts) == 1:
        axis, value, side = edge
        extent = h if axis == "y" else w
        if 0 < value < extent:
            fixed[axis] = value if side in ("bottom", "left") else extent - value

    features: list[dict[str, Any]] = []
    index = 0
    for callout in callouts:
        # The slot lies along the axis it is spaced on, so its LENGTH eats into the span
        # and its WIDTH into the cross axis.
        if callout.length >= span or callout.width >= across:
            continue
        margin = callout.length
        usable = span - 2 * margin
        if usable <= 0:
            continue
        if positions:
            placed = positions
        else:
            count = callout.count
            if count == 1:
                placed = [span / 2.0]
            else:
                step = usable / (count - 1)
                placed = [margin + step * i for i in range(count)]
        for pos in placed:
            index += 1
            cx, cy = (pos, across / 2.0) if along_x else (across / 2.0, pos)
            cx, cy = fixed.get("x", cx), fixed.get("y", cy)
            features.append({
                "kind": "feature",
                "id": f"slot{index}",
                "feature_type": "slot",
                "center": [round(cx, 3), round(cy, 3)],
                # The slot lies along the axis it is spaced on -- the rule stated
                # above -- and the emitters cut along +X unless told otherwise, so a
                # column of slots was being cut sideways. `angle` is the long axis,
                # degrees from +X, the same convention the ink fitter reports.
                "params": {"length": callout.length, "width": callout.width,
                           "angle": 0.0 if along_x else 90.0},
                "source": "ocr",
                "status": "proposed",
                # `read` when the sheet's own margin/pitch chain LOCATED them;
                # `midline_default` when it did not and this is a layout, not a
                # location. Nothing downstream may confuse the two.
                "position_source": "read" if located else placement,
            })
    if not features:
        return [], {}
    unread = sum(1 for c in callouts if c.length == c.width)
    return features, {
        "slots_placed_from": placement,
        **({"slot_edge_offset": {"axis": edge[0], "value": edge[1], "from": edge[2]}}
           if fixed else {}),
        # A slot the sheet sized by its WIDTH alone is modelled as wide as it is long
        # until the ink supplies its length; the caller says so to the operator.
        **({"slot_length_unread": unread} if unread else {}),
        "slot_callouts": [
            {"count": c.count, "width": c.width, "length": c.length, "evidence": c.evidence}
            for c in callouts
        ],
    }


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
    drawn_aspect: float | None = None,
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
    # A LABELLED overall is consulted first: it is the only text evidence that states
    # WHICH dimension it is. Everything below infers the outline from adjacency, position
    # or magnitude, and each of those has put a wrong number on a real part.
    labelled = labelled_overall(ocr_text or "")
    if labelled is not None:
        lw, lh = labelled
        # A LABEL SAYS WHICH NUMBER IS WHICH; THE DRAWING SAYS WHICH WAY THE PART
        # LIES, and when the two disagree the drawing is the one that cannot be a
        # transcription slip. Transposed only when the stated pair contradicts what
        # was drawn AND its inverse agrees -- a pair that matches neither is left
        # alone, because then the outline was wrong, not the label. MEASURED
        # 2026-09-12 on 590-260625-9253-MH: `Overall Width: 50.0 / Height: 40.0` from
        # the doc lane, a plate drawn 40 wide by 50 tall (0.801), and every downstream
        # stage -- profile, slot position, parity -- built on the swap.
        oriented: tuple[float, float] | None = None
        if drawn_aspect and drawn_aspect > 0 and lw > 0 and lh > 0:
            stated_a, flipped_a = lw / lh, lh / lw
            if (abs(stated_a / drawn_aspect - 1.0) > 0.12
                    and abs(flipped_a / drawn_aspect - 1.0) <= 0.08):
                oriented = (lw, lh)
                lw, lh = lh, lw
        graph_t = graph.thickness()
        if gauge is not None:
            thickness = float(gauge)
        elif graph_t is not None and 0.2 <= float(graph_t) <= 50.0:
            thickness = float(graph_t)
        else:
            thickness = min(max(min(lw, lh) * 0.02, 1.0), 12.0)
        return _with_depth(
            PlateDims(
                lw, lh, thickness, gauge is None and graph_t is None,
                "ocr_callout", "ocr_callout", oriented_by_drawing=oriented,
            ),
            positioned,
        )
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


def profile_to_mm(
    points: list[tuple[float, float]] | None, w: float, h: float
) -> list[list[float]] | None:
    """A measured page-normalised outline, fitted to the READ extent, in mm.

    The two halves of an outline come from different evidence and neither can do the
    other's job. The SHAPE is measured — `detect_part_outline` traces the part's boundary
    and reports its corners — while the SIZE comes from the dimensions the sheet states.
    Fitting the contour's own bounding box onto (w, h) keeps both: the profile is exactly
    as wide and as tall as the drawing says, and every corner in between sits where the
    part actually turns.

    This is deliberately shape-BLIND. It does not know what an L is, and it must not:
    the next drawing is a T, a trapezoid, or a blank with two notches, and a reader that
    recognises named shapes only ever reads the shapes someone already named. MEASURED
    2026-09-11 on 407-260624-1798-HX-CAD-407 — a notched blank whose bounding box carries
    26.7 % more material than the part.

    ``None`` for anything that is not a usable polygon: fewer than 4 corners, or a
    degenerate bounding box. The caller then emits the rectangle it always did.
    """
    if not points or len(points) < 4 or w <= 0 or h <= 0:
        return None
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    if (x1 - x0) <= 0 or (y1 - y0) <= 0:
        return None
    out: list[list[float]] = []
    for x, y in zip(xs, ys):
        u = (x - x0) / (x1 - x0)
        # Image rows grow downward; a profile's Y grows up.
        v = 1.0 - (y - y0) / (y1 - y0)
        out.append([round(u * w, 3), round(v * h, 3)])
    return out


def _plate_ir_from_graph(
    graph: ConstraintGraph,
    ocr_text: str,
    positioned: ExtentBinding | None = None,
    ink_holes: InkHoles | None = None,
    sheet_gauge: float | None = None,
    profile_points: list[tuple[float, float]] | None = None,
    drawn_aspect: float | None = None,
) -> dict[str, Any] | None:
    dims = _plate_dims(graph, ocr_text, positioned, sheet_gauge=sheet_gauge,
                       drawn_aspect=drawn_aspect)
    if dims is None:
        return None
    w, h, thickness, synthetic_thickness = dims.w, dims.h, dims.thickness, dims.synthetic_thickness
    _measured_profile = profile_to_mm(profile_points, w, h)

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
    # SLOTS. `slot`/`obround` are in REALIZED_FEATURE_TYPES — the emitter can cut one
    # given a centre and length/width — and nothing in the product was building them,
    # so a sheet whose only features are 長穴 shipped an unbroken plate. MEASURED
    # 2026-09-11 on 162-260701-940-BIN-162-CAD-162: two 長穴 (10x20) in an 80 x 150 x 4.5
    # plate, `features: 0`.
    #
    # The COUNT and the SIZE are read off the sheet; the POSITION is not stated in any
    # form this lane can resolve, so the slots are laid out evenly along the long axis
    # and stamped `midline_default`, exactly as the hole repair does. That mark is what
    # separates a placed feature from a located one, and it travels with the feature so
    # the operator moves them rather than trusting them.
    slot_features, slot_meta = _slots_from_callouts(ocr_text, w, h)
    if slot_features:
        features.extend(slot_features)
        hole_meta.update(slot_meta)
    # ONLY WHEN THEY WERE PLACED. A margin/pitch chain that balances the span has
    # located the slots -- `position_source: read` says so on every one -- and telling
    # the operator "the drawing does not state their positions" about features the
    # drawing just stated is wrong twice: once as a fact, and once because an unknown
    # clarify code is HARD, so the note alone blocked a verified reading and sent it to
    # the VLM (MEASURED 2026-09-12, 162-260701-940-BIN).
    if slot_features and slot_meta.get("slot_length_unread"):
        from factory_kernel.verify import slot_length_note

        clarify.append(slot_length_note(int(slot_meta["slot_length_unread"])))
    if slot_features and slot_meta.get("slots_placed_from") != "margin_pitch_chain":
        clarify.append(
            {
                "code": "slot_position",
                "message_en": (
                    f"{len(slot_features)} slot(s) read from the callout and placed on the "
                    "centreline — the drawing does not state their positions. Move them "
                    "to the drawn locations before quoting."
                ),
                "message_ja": (
                    f"注記から長穴{len(slot_features)}個を読み取り、中心線上に配置しました。"
                    "図面上の位置に移動してください。"
                ),
            }
        )
    if not features and graph.expected_hole_count:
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

    # A PROFILE THAT EXCLUDES THE PART'S OWN FEATURES IS NOT THE PART'S PROFILE. The
    # contour lane traces ink, and on a sheet where an extension line runs from the
    # outline down to a feature, the ink is one blob: the tracer walks the boundary,
    # dives along that line, around the feature and back, and returns a shape with the
    # feature cut out of it.
    #
    # MEASURED 2026-09-13 on 590-260625-9253-MH. A 40 x 50 plate came back as ten
    # points with a notch reaching from the top edge down to y = 24 -- exactly where
    # the slot's two `12.0` extension lines run -- and the operator was shown a torn
    # plate. It does not self-intersect and it fills 0.76 of its box, which is what a
    # real L-bracket fills, so neither of those tests can refuse it. What refuses it is
    # the reading's own features: the slot this same IR places at (20, 30) lies OUTSIDE
    # that boundary, and both cannot be right.
    #
    # The rectangle the extent states is kept instead -- the same fallback as a profile
    # that was never measured.
    if _measured_profile and features:
        from factory_kernel.hole_normalize import hole_inside_path

        _poly = [(float(p[0]), float(p[1])) for p in _measured_profile]
        _outside = [
            f for f in features
            if isinstance(f, dict) and isinstance(f.get("center"), list)
            and len(f["center"]) == 2
            and not hole_inside_path({"center": f["center"], "diameter": 0.0}, _poly)
        ]
        if _outside:
            hole_meta["profile_excluded_features"] = [
                str(f.get("id") or "") for f in _outside
            ]
            _measured_profile = None

    ir: dict[str, Any] = {
        "units": _units_from_graph(graph),
        "view": "front",
        "entities": [
            (
                {"kind": "polygon", "id": "plate", "points": _measured_profile}
                if _measured_profile
                else {"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": w, "height": h}
            ),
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
            **({"extent_oriented_by_drawing": {"stated": list(dims.oriented_by_drawing),
                                                "used": [w, h]}}
               if dims.oriented_by_drawing else {}),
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

    # ANY SECTION, NOT AN L. A bend record that carries a leg chain (`legs` + `turns_deg`) is
    # built as that chain -- a channel, a Z, a hat -- and a two-leg record as the L it always
    # was, now with its bend radius in the section. Both through `sheet_form`, the one builder
    # every formed part shares (it used to be a fixed six-point polygon written out here).
    from factory_kernel.sheet_form import formed_ir, make_section

    sec = None
    chain = (bend or {}).get("legs") if bend else None
    if chain and (bend or {}).get("turns_deg") is not None:
        turns = list(bend["turns_deg"])
        start = bend.get("start_deg")
        for r in (radius, 0.0):
            sec = make_section(chain, turns, thickness, r, start if start is not None else 0.0)
            if sec is not None:
                break
    if sec is None:
        # The L every builder has always made: web `leg_a` along x, flange `leg_b` up from x = 0.
        # A radius the legs cannot hold falls back to the sharp corner rather than to no part.
        for r in (radius, 0.0):
            sec = make_section([leg_b, leg_a], [angle], thickness, r, -angle)
            if sec is not None:
                break
    if sec is None:
        return None
    built = formed_ir(sec, width, base={"units": _units_from_graph(graph), "view": "front"})
    built["ops"][0].pop("op", None)
    out = {
        "units": built["units"],
        "view": built["view"],
        "entities": built["entities"],
        "dimensions": built["dimensions"],
        "features": [],
        "ops": built["ops"],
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
            "formed_section": built["metadata"]["formed_section"],
        },
    }
    return out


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
    profile_points: list[tuple[float, float]] | None = None,
    drawn_aspect: float | None = None,
) -> tuple[dict[str, Any] | None, float]:
    """Build SketchIR dict from constraint graph; return (ir, confidence).

    ``positioned`` (``dimension_binding``) is the plate extent read by WHERE the
    numbers sit on the page; plates use it before the largest-linears guess.
    ``ink_holes`` (``ink_holes``) are the holes the sheet drew, at the scale the
    dimension lines gave; plates use them when the text cannot place the pattern.
    """
    family = graph.part_family
    bend_meta = graph.metadata.get("bend")

    # A FLAT sheet part is still sheet metal. `classify_part_family` answers
    # SHEET_METAL_BEND to the words "sheet metal", which the doc lane writes for every
    # sheet drawing — flat blanks included — and the branch below then built a formed
    # angle and INVENTED the extrude length, because a bracket needs a third dimension
    # the drawing never gave.
    # MEASURED 2026-09-11 on 407-260624-1798-HX-CAD-407: a flat 1394 x 654 x 4t SUS304
    # blank, read correctly by the VLM, came back as an L-profile extruded
    # 228.89999999999998 mm — a number on no dimension line of that sheet, carried as
    # `synthetic_dimension`, and so thin against its legs that the operator saw an empty
    # viewer. An earlier run of the SAME file produced a 4 mm L-section extruded 259.
    # `bend_evidence` already states the rule — "A radius is not a bend. Two numbers are
    # not a bend. The words above are." — but only the REPAIR path ever asked it. Asking
    # it here means a formed part is built from evidence of forming, and everything else
    # is emitted as the flat development the drawing actually shows.
    if family in ("sheet_metal_bend", "l_profile"):
        # Local import: `cad_j_repair` imports this module, so a module-level import is
        # circular.
        from factory_kernel.cad_j_repair import bend_evidence

        if bend_evidence(ocr_text) is None:
            family = "plate"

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
            graph, ocr_text, positioned, ink_holes, sheet_gauge=sheet_gauge,
            profile_points=profile_points,
            drawn_aspect=drawn_aspect,
        )
        if ir:
            ir.setdefault("metadata", {})
            ir["metadata"]["pipeline_a"] = True
            ir["metadata"]["confidence"] = graph.confidence
            return ir, graph.confidence

    return None, graph.confidence
