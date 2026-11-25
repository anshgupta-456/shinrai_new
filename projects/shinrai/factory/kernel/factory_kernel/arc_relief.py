"""A radius dimensioned from a centre OFF the part is a bite out of its edge.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. normaldrawing_1 is a saddle: 1150 x 550 x 3.2 with a large arc cut out of its top
edge, and the arc is **63.6 % of that part's volume**. The pipeline emitted a plain
rectangle and said nothing about it — the single largest defect in the whole factory lane,
measured 2026-09-07 against the customer's own plate body.

WHAT THE SHEET ACTUALLY SAYS. Two things, and they are enough:

* an ``R 551`` callout pointing at the arc, and
* a dimension stack on the part's right reading **551 then 215**, top to bottom.

That stack is how a draughtsman places a centre that is not on the part: the first
segment is the radius itself, the rest is the distance from the arc's lowest point to
the far edge. Their sum, 766, is the centre's height above the bottom edge — and the
plate is only 550 tall, so a stack that OVERSHOOTS the part by exactly a printed radius
is the signature this looks for.

WHY IT IS NOT A GUESS. The sheet also prints ``R 576``, 25 mm larger, and the vision
model picks that one every time (measured: 576 on both prompts and both seeds, while
reading the centre 575, 766 exactly right). The stack decides between them, because
766 - 551 = 215 is printed on the sheet and 766 - 576 = 190 is not. Rendered and scored
against the customer's solid: R551 passes at 0.00 % bbox and 0.79 % volume, R576 fails
at 7.74 %.

WHY A CIRCULAR CUT AND NOT AN ARC IN THE OUTLINE. The model returns the outline as a
closed path with one arc segment spanning the full 1150 chord, which is why it needs a
radius of at least 575 — and `paths.arc_centre` rejects it outright: "arc radius 551.0
cannot span a chord of 1150.0". The arc's ends are NOT the plate's corners; they are
where it crosses the top edge, at x = 68 and 1082, and a circle subtracted from the
rectangle puts them there without anybody having to state them.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from .ir import ClarifyItem

#: A radius callout. ``R 551``, ``R551``, ``R=551``.
RADIUS_CALLOUT = re.compile(r"(?i)\bR\s*=?\s*(\d+(?:\.\d+)?)")
#: Two printed numbers are the same number within this fraction.
MATCH_TOL = 0.02
#: Labels share a column when their x centres are within this multiple of the median
#: text height. A dimension stack is drawn on one line; hand lettering is not exact.
COL_TOL_FRAC = 1.2
#: A stack shorter than this is not a stack.
MIN_STACK = 2
#: How far a stack's own implied scale may sit from the sheet's established one.
#:
#: THIS IS WHAT PICKS THE RIGHT STACK. normaldrawing_1 has two columns whose top element
#: is 551: the true one at the part's right edge reading 551 | 215, and a false one
#: mid-sheet where the R551 leader text happens to share an x with the 100 and 50 that
#: dimension the hole rows. Both overshoot the part, so overshoot alone cannot separate
#: them. Their SCALES can: consecutive labels of a real stack stand (v_i + v_i+1)/2
#: millimetres apart, which puts the true stack at 2.379 page units per mm against the
#: 2.414 the sheet's confirmed 100|475|475|100 chain establishes -- 1.4 % -- while the
#: false one demands 2.906 and then 2.32 for its two gaps, and agrees with nothing.
SCALE_TOL = 0.06
#: The arc must reach at least this fraction of the part's depth to be worth cutting;
#: below it the "arc" is a corner radius and belongs to the outline, not to a relief.
MIN_DEPTH_FRAC = 0.05


@dataclass(frozen=True)
class ArcRelief:
    """A circular bite out of one edge, every number of it printed on the sheet."""

    radius: float
    #: Centre in the part's own frame, origin at its bottom-left corner.
    centre: tuple[float, float]
    #: Which edge the bite is taken out of.
    edge: str                      # "top" | "bottom"
    #: How far the arc's deepest point sits from the OPPOSITE edge.
    depth: float
    #: Half the chord where the arc crosses the cut edge.
    half_chord: float
    #: The printed stack this was read from, in the order it is drawn.
    stack: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "radius": round(self.radius, 4),
            "centre": [round(self.centre[0], 4), round(self.centre[1], 4)],
            "edge": self.edge,
            "depth": round(self.depth, 4),
            "half_chord": round(self.half_chord, 4),
            "stack": [round(v, 4) for v in self.stack],
        }


def radius_callouts(ocr_text: str) -> list[float]:
    """Every ``R###`` on the sheet, largest first.

    Corroboration only, never a requirement: measured 2026-09-07 on normaldrawing_1, the
    OCR splits the full-width ``Ｒ`` from its ``576`` into separate tokens and reads the
    ``R`` of ``R 551`` as a bare hyphen, so a rule that INSISTED on a radius callout
    would have found neither of the two printed on that sheet.
    """
    blob = (ocr_text or "").replace("Ｒ", "R").replace("ｒ", "R")
    out: set[float] = set()
    for m in RADIUS_CALLOUT.finditer(blob):
        try:
            v = float(m.group(1))
        except ValueError:
            continue
        if v > 0:
            out.add(v)
    return sorted(out, reverse=True)


def _centre(box: Sequence[float], axis: str) -> float:
    return (box[0] + box[2]) / 2.0 if axis == "x" else (box[1] + box[3]) / 2.0


def _columns(items: list[Any]) -> list[list[Any]]:
    """Positioned numbers grouped into vertical stacks, each ordered TOP-DOWN.

    Page coordinates, so the smallest y is the top of the sheet.
    """
    if len(items) < MIN_STACK:
        return []
    heights = sorted(abs(i.bbox[3] - i.bbox[1]) for i in items)
    tol = max(1e-9, COL_TOL_FRAC * heights[len(heights) // 2])
    ordered = sorted(items, key=lambda i: _centre(i.bbox, "x"))
    groups: list[list[Any]] = []
    cur = [ordered[0]]
    for it in ordered[1:]:
        if _centre(it.bbox, "x") - _centre(cur[-1].bbox, "x") <= tol:
            cur.append(it)
        else:
            groups.append(cur)
            cur = [it]
    groups.append(cur)
    return [
        sorted(g, key=lambda i: _centre(i.bbox, "y"))
        for g in groups
        if len(g) >= MIN_STACK
    ]


def _close(a: float, b: float, tol: float = MATCH_TOL) -> bool:
    return b > 0 and abs(a - b) / b <= tol


def _stack_scale(col: list[Any], order_top_down: bool) -> float | None:
    """Page units per millimetre implied by a stack, under the chain law.

    Consecutive labels of a run of segments stand (v_i + v_i+1)/2 mm apart, so a stack
    of n labels gives n-1 estimates of the drawing's scale. Returns their mean, or
    ``None`` when they disagree with each other -- a run whose own gaps cannot agree on
    one scale is not a run of segments.
    """
    pts = sorted(col, key=lambda i: _centre(i.bbox, "y"))
    if not order_top_down:
        pts = list(reversed(pts))
    vals = [float(i.value) for i in pts]
    pos = [_centre(i.bbox, "y") for i in pts]
    est = []
    for i in range(len(vals) - 1):
        w = (vals[i] + vals[i + 1]) / 2.0
        if w <= 0:
            return None
        est.append(abs(pos[i + 1] - pos[i]) / w)
    if not est:
        return None
    mean = sum(est) / len(est)
    if mean <= 0:
        return None
    if any(abs(e - mean) / mean > SCALE_TOL for e in est):
        return None
    return mean


def find_arc_relief(
    width: float,
    height: float,
    *,
    ocr_text: str,
    linears: Iterable[Any],
    scale: float | None = None,
) -> tuple[ArcRelief | None, str]:
    """The bite the sheet describes, or ``None`` and the reason there is none.

    ``linears`` is anything with ``.value`` and ``.bbox`` in page coordinates --
    ``dimension_binding.PositionedLinear``. Never raises.
    """
    try:
        width, height = float(width), float(height)
        if width <= 0 or height <= 0:
            return None, "no plate to cut"
        radii = radius_callouts(ocr_text)
        items = [
            d for d in linears
            if getattr(d, "bbox", None) is not None
            and len(d.bbox) >= 4
            and float(getattr(d, "value", 0)) > 0
        ]
        best: tuple[int, float, ArcRelief] | None = None
        why = "no dimension stack overshoots the part"
        for col in _columns(items):
            values = [float(i.value) for i in col]
            # The radius is the segment NEAREST the centre, so it is the stack's first
            # element when the centre is above the part and its last when below. Both
            # are read; neither is assumed.
            for edge, order in (("top", values), ("bottom", list(reversed(values)))):
                r = order[0]
                rest = order[1:]
                if not rest:
                    continue
                # THE SIGNATURE. A stack drawn beside a part normally sums to that
                # part's extent. One that OVERSHOOTS it is measuring from a centre that
                # is not on the part, and the segment nearest that centre is the radius.
                # A radius reaching off the part is larger than the offset left over, so
                # it is also the stack's largest element.
                if r < max(rest):
                    continue
                # The stack must be drawn at the SHEET's scale. Without that check the
                # R551 leader text and two unrelated hole dimensions that share an x on
                # normaldrawing_1 read as a stack and place the arc 65 mm too deep.
                own = _stack_scale(col, edge == "top")
                if own is None:
                    why = f"stack {order} is not drawn at one scale"
                    continue
                if scale and abs(own - scale) / scale > SCALE_TOL:
                    why = (
                        f"stack {order} is drawn at {own:.3f} units/mm, the sheet at "
                        f"{scale:.3f}"
                    )
                    continue
                match = next((q for q in radii if _close(r, q)), r)
                depth = float(sum(rest))
                centre_h = match + depth
                # The centre must sit OUTSIDE the part -- that is what makes this a bite
                # rather than a hole -- and the arc must actually reach into it.
                if centre_h <= height or depth >= height:
                    why = f"stack {order} places the centre inside the part"
                    continue
                over = centre_h - height
                if over >= match:
                    why = f"R{match:g} never reaches the edge from {centre_h:g}"
                    continue
                half_chord = math.sqrt(match * match - over * over)
                if half_chord > width / 2.0:
                    why = (
                        f"R{match:g} at {centre_h:g} would cut the whole edge away "
                        f"(chord {2 * half_chord:.0f} > {width:.0f})"
                    )
                    continue
                if (height - depth) < MIN_DEPTH_FRAC * height:
                    why = "the arc barely enters the part — a corner radius, not a relief"
                    continue
                cy = centre_h if edge == "top" else -depth - match + height
                cand = ArcRelief(
                    radius=match,
                    centre=(width / 2.0, cy),
                    edge=edge,
                    depth=depth,
                    half_chord=half_chord,
                    stack=tuple(order),
                )
                # A stack whose radius is ALSO printed as an R callout is corroborated by
                # a second, independent reading, and outranks one that is not. Within a
                # tier, prefer the deepest bite the sheet supports: a stack that explains
                # more of the outline is the one dimensioning the outline.
                tier = 1 if any(_close(match, q) for q in radii) else 0
                key = (tier, height - cand.depth)
                if best is None or key > (best[0], best[1]):
                    best = (tier, height - cand.depth, cand)
        if best is None:
            return None, why
        if not best[0] and not any(abs(q - best[2].radius) <= 0.15 * best[2].radius for q in radii):
            # A stack alone is only a signature: a single misread number makes a column of ordinary
            # dimensions "overshoot" the part. A bite is cut only where the sheet ALSO prints a radius
            # of that size (a sheet draws two concentric arcs, so "of that size", not "the same").
            return None, "a stack overshoots the part but no printed R callout is of its radius"
        note = (
            "read from the printed stack, radius corroborated by an R callout"
            if best[0] else "read from the printed stack"
        )
        return best[2], note
    except Exception as exc:  # noqa: BLE001 — a relief we cannot read is not a failed job
        return None, f"unreadable:{type(exc).__name__}"


def apply_arc_relief(
    ir: dict[str, Any],
    *,
    ocr_text: str,
    linears: Iterable[Any],
    scale: float | None = None,
) -> tuple[dict[str, Any], list[ClarifyItem]]:
    """Cut the sheet's arc out of the plate. Returns the SAME ``ir`` when there is none."""
    try:
        rect = next(
            (e for e in (ir.get("entities") or [])
             if isinstance(e, dict) and str(e.get("kind")) == "rect"),
            None,
        )
        if rect is None:
            return ir, []
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
        rid = str(rect.get("id") or "plate")
        ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
        add = next(
            (o for o in ops
             if str(o.get("profile") or "") == rid
             and str(o.get("op") or "add").lower() == "add"),
            None,
        )
        if add is None:
            return ir, []
        # Already cut? Do not stack a second bite on the same plate.
        if any(str(o.get("op") or "").lower() == "cut" for o in ops):
            return ir, []
        relief, why = find_arc_relief(
            w, h, ocr_text=ocr_text, linears=linears, scale=scale
        )
        radii = radius_callouts(ocr_text)
        if relief is None:
            if not radii:
                return ir, []
            # The sheet calls out a radius and we could not place it. Say so: on a part
            # like normaldrawing_1 that is most of the material.
            return ir, [ClarifyItem(
                code="arc_relief_unplaced",
                message_en=(
                    f"The drawing calls out R{radii[0]:g} but its centre could not be "
                    f"placed from the printed dimensions ({why}). If that radius cuts the "
                    "outline, this model is missing it — check the profile before quoting."
                ),
                message_ja=(
                    f"図面に R{radii[0]:g} の指示がありますが、記載寸法から中心位置を"
                    f"特定できませんでした（{why}）。輪郭を切り欠く半径の場合、この"
                    "モデルには反映されていません — 見積前に外形をご確認ください。"
                ),
            )]

        return cut_relief(ir, relief)
    except Exception:  # noqa: BLE001
        return ir, []


def cut_relief(ir: dict[str, Any], relief: ArcRelief) -> tuple[dict[str, Any], list[ClarifyItem]]:
    """Subtract ``relief`` (a circle) from the plate's rectangle. The SAME ``ir`` when it cannot be."""
    try:
        rect = next((e for e in (ir.get("entities") or [])
                     if isinstance(e, dict) and str(e.get("kind")) == "rect"), None)
        if rect is None:
            return ir, []
        h = float(rect.get("height") or 0)
        rid = str(rect.get("id") or "plate")
        ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
        add = next((o for o in ops if str(o.get("profile") or "") == rid
                    and str(o.get("op") or "add").lower() == "add"), None)
        if add is None or any(str(o.get("op") or "").lower() == "cut" for o in ops):
            return ir, []
        cid = f"{rid}_relief"
        height_mm = float(add.get("height") or 0) or 1.0
        out = dict(ir)
        out["entities"] = [
            *(ir.get("entities") or []),
            {"kind": "circle", "id": cid,
             "center": [round(relief.centre[0], 4), round(relief.centre[1], 4)],
             "diameter": round(2.0 * relief.radius, 4)},
        ]
        out["ops"] = [*ops, {"kind": "extrude", "profile": cid,
                             "height": height_mm, "op": "cut"}]
        dims = list(ir.get("dimensions") or [])
        dims.append({"type": "radius", "id": "arc_relief_r", "value": relief.radius,
                     "target": cid, "source": "ocr_callout" if relief.stack else "ink_measured"})
        out["dimensions"] = dims
        meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
        meta["arc_relief"] = relief.to_dict()
        out["metadata"] = meta
        how_en = (f"read from the stack {' + '.join(f'{v:g}' for v in relief.stack)} beside the part"
                  if relief.stack else "measured from the arc drawn on the sheet")
        how_ja = (f"寸法列 {' + '.join(f'{v:g}' for v in relief.stack)} より" if relief.stack
                  else "図面に描かれた円弧の測定より")
        return out, [ClarifyItem(
            code="arc_relief_applied",
            message_en=(
                f"A R{relief.radius:g} arc is cut out of the {relief.edge} edge, its centre "
                f"{relief.centre[1]:.0f} mm from the bottom — {how_en}. The cut reaches "
                f"{h - relief.depth:.0f} mm into a {h:.0f} mm part, so confirm the profile."
            ),
            message_ja=(
                f"R{relief.radius:g} の円弧を{'上' if relief.edge == 'top' else '下'}辺から"
                f"切り欠きました（中心は下辺から {relief.centre[1]:.0f} mm、{how_ja}）。"
                f"切り込みは {h:.0f} mm の部品に対し {h - relief.depth:.0f} mm です — 外形をご確認ください。"
            ),
        )]
    except Exception:  # noqa: BLE001
        return ir, []
