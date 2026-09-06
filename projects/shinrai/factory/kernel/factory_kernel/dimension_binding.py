"""Bind the plate's extent to the numbers written WHERE an extent is written.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Pipeline A built a 991 x 911 plate for a 495 x 660 part (STL-RESCORE-2026-09-04)
because its rule was "the two largest linears on the sheet are the outline". They were
not; they were somewhere else on the drawing. A draughtsman does not put the overall
width anywhere: it sits in a band directly above or below the outline, centred on it,
and the overall height sits in the band to its left or right. That position is
deterministic evidence the sheet already carries — the OCR region's bbox — and it is
the evidence this module uses. Magnitude is only the tie-break INSIDE a band.

WHAT. Given the part's outline on the page (from ``geometry_cv.detect_part_outline``,
normalised) and every linear dimension with a normalised bbox, pick the width from the
horizontal band and the height from the vertical band. A number inside the outline is a
feature dimension; a number outside both bands belongs to another view, a table, or the
title block, and is ignored here no matter how large it is. Either axis may come back
unbound — the caller keeps its old fallback for that axis and says so in the source.

WHAT IT IS NOT. It does not read pixels, does not measure the outline against the
number (the §6 re-projection does that after the solid exists), and never invents a
value: every candidate is an OCR reading that already existed. The result carries
``source: ocr_positioned`` so the resolver can rank it between a printed ``W×H``
callout and a bare largest-linear guess.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 — normalised, top-left origin

#: A candidate's centre must lie within this fraction of the outline's span from the
#: outline's centre, along the axis it dimensions. Chained segment callouts sit off-centre
#: and still qualify; a neighbouring view's callouts do not.
CENTER_TOL = 0.30
#: A candidate must sit within this fraction of the outline's span beyond its edge.
#: Dimension rows stack outward from the outline; a table half a page away does not.
MAX_GAP = 0.35
#: How far out a candidate may sit when it is EXACTLY centred on the axis it dimensions.
#: A drawing states an overall extent on the outermost row of a chain, and that row can
#: sit far outside a slender part: measured on normaldrawing_1 (2026-09-05), the chain row
#: (100|475|475|100) is 0.19 of the plate's height below it while the overall 1150 is 0.67
#: below — outside MAX_GAP, so the lane bound a chain term and called it the width.
FAR_GAP = 1.00
#: ...and out there it must be centred this exactly. A far band with the ordinary
#: tolerance would swallow notes and neighbouring views; convention says the value that
#: states an extent is centred on that extent, so precision of centring is what earns the
#: distance. On the same sheet 1150 is 0.5 % off centre and every number that must NOT be
#: caught out there is 46-105 % off.
FAR_CENTER_TOL = 0.10
#: A bound axis whose value disagrees with the outline's pixels by more than this FACTOR
#: is not a dimension of that axis at all — it is a callout that happened to sit in the
#: band. Ordinary disagreement (a rounded value, the stroke's own width, a part drawn
#: slightly out of scale) stays a note, as it always did; this is for the category error.
#: Measured on normaldrawing_1 (2026-09-05): a handwritten phi-13 whose phi the OCR
#: dropped bound as the plate's HEIGHT — 13 mm against 516 mm of pixels, a factor of 40.
GROSS_SCALE_FACTOR = 2.0
#: Below this normalised span the "outline" is a glyph or a leader, not the part.
MIN_OUTLINE_SPAN = 0.05
#: Normalised coordinates beyond this are the wrong unit convention, not a position.
_MAX_NORM = 1.02


@dataclass(frozen=True)
class PositionedLinear:
    value: float
    bbox: Box
    page: int = 1
    region_id: str | None = None


@dataclass(frozen=True)
class AxisBinding:
    value: float
    bbox: Box
    region_id: str | None
    side: str  # above | below | left | right | span | measured
    #: ``ocr_positioned`` (a number in the band), ``ink_span`` (a number ON the
    #: dimension line whose ends are the outline's edges), ``cv`` (measured from the
    #: outline's pixels at a scale other bindings established).
    source: str = "ocr_positioned"

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "bbox": [round(v, 4) for v in self.bbox],
            "region_id": self.region_id,
            "side": self.side,
            "source": self.source,
        }


@dataclass(frozen=True)
class Span:
    """A dimension line the ink lane found: a measured distance in pixels, normalised
    ends on the page, on one axis."""

    axis: str                    # "x" | "y"
    start: tuple[float, float]   # normalised, top-left
    end: tuple[float, float]
    span_px: float
    #: Which ink the line was found in. ``ink_span`` is the thin mask — a line the WEIGHT
    #: filter agreed was thin, so a dimension by construction. ``ink_span_full`` is the
    #: full-ink fallback for sheets with no weight hierarchy: it passed a geometric test
    #: only, and on a page where every stroke is heavy that test admits candidates a
    #: dimension line and a part edge both satisfy. The two are not the same evidence and
    #: `_EVIDENCE_RANK` does not treat them as such.
    source: str = "ink_span"

    @property
    def lo(self) -> float:
        return min(self.start[0], self.end[0]) if self.axis == "x" else min(self.start[1], self.end[1])

    @property
    def hi(self) -> float:
        return max(self.start[0], self.end[0]) if self.axis == "x" else max(self.start[1], self.end[1])

    @property
    def pos(self) -> float:
        return self.start[1] if self.axis == "x" else self.start[0]


@dataclass(frozen=True)
class SpanBinding:
    span: Span
    value: float
    region_id: str | None
    bbox: Box

    @property
    def px_per_mm(self) -> float:
        return self.span.span_px / self.value if self.value > 0 else 0.0


@dataclass(frozen=True)
class ScaleEstimate:
    px_per_mm: float
    support: int              # spans whose ratio agrees with the median
    outliers: tuple[str, ...]  # region ids whose number does not match their span

    def to_dict(self) -> dict[str, Any]:
        return {"px_per_mm": round(self.px_per_mm, 5), "support": self.support, "outliers": list(self.outliers)}


@dataclass(frozen=True)
class ExtentBinding:
    outline: Box
    width: AxisBinding | None
    height: AxisBinding | None
    candidates: int
    notes: tuple[str, ...] = ()
    scale: ScaleEstimate | None = None
    #: The part's DEPTH, from the view that shares the primary's rows — the side view
    #: drawn beside it — bound the same way: a span across that view's ink, or measured
    #: from its pixels at the page's scale. A thick block's thickness lives here, not in
    #: a ``t=`` gauge.
    depth: AxisBinding | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "outline": [round(v, 4) for v in self.outline],
            "width": self.width.to_dict() if self.width else None,
            "height": self.height.to_dict() if self.height else None,
            "candidates": self.candidates,
            "notes": list(self.notes),
            "scale": self.scale.to_dict() if self.scale else None,
            "depth": self.depth.to_dict() if self.depth else None,
        }


#: A number sits ON its dimension line when its centre is within this (normalised) of
#: the line on the other axis and inside the span along it. JIS writes it ≈3.5 mm above.
TEXT_GAP = 0.035
#: A span matches the outline's extent when both ends are within this of its edges.
SPAN_EDGE_TOL = 0.03
#: Ratios within this of the median agree.
SCALE_AGREE = 0.04


def bind_spans(spans: Iterable[Span], linears: Iterable[PositionedLinear], *, page: int = 1) -> list[SpanBinding]:
    """Each dimension line takes the nearest number written on it; a number binds once."""
    lin = [d for d in linears if d.page == page]
    used: set[int] = set()
    out: list[SpanBinding] = []
    for s in spans:
        best: tuple[float, int] | None = None
        for i, d in enumerate(lin):
            if i in used:
                continue
            cx, cy = (d.bbox[0] + d.bbox[2]) / 2.0, (d.bbox[1] + d.bbox[3]) / 2.0
            along, across = (cx, cy) if s.axis == "x" else (cy, cx)
            if not (s.lo - 0.01 <= along <= s.hi + 0.01):
                continue
            gap = abs(across - s.pos)
            if gap > TEXT_GAP:
                continue
            if best is None or gap < best[0]:
                best = (gap, i)
        if best is not None:
            used.add(best[1])
            d = lin[best[1]]
            out.append(SpanBinding(span=s, value=d.value, region_id=d.region_id, bbox=d.bbox))
    return out


def estimate_scale(bindings: Iterable[SpanBinding], *, agree: float = SCALE_AGREE) -> ScaleEstimate | None:
    ratios = [(b.px_per_mm, b.region_id or "?") for b in bindings if b.px_per_mm > 0]
    if not ratios:
        return None
    values = sorted(r for r, _ in ratios)
    median = values[len(values) // 2]
    support = [rid for r, rid in ratios if abs(r - median) <= agree * median]
    outliers = [rid for r, rid in ratios if abs(r - median) > agree * median]
    # With two ratios that disagree there is no majority; the median is one of them and
    # the other is an outlier, which is an honest description, not a resolution.
    return ScaleEstimate(px_per_mm=median, support=len(support), outliers=tuple(outliers))


def _in_band(gap: float, off_center: float, center_tol: float, max_gap: float) -> bool:
    """Is a candidate in the band that dimensions an axis?

    ``gap`` is how far outside the outline the candidate sits, ``off_center`` how far off
    that axis' centre — both in units of the axis' own span, so one rule reads both axes.

    This is the NEAR band, unchanged: within ``max_gap`` of the edge and within the
    ordinary centring tolerance, so a chained segment callout still qualifies. Rows
    further out are handled by ``_far_candidate`` and the second pass that reads it.
    """
    if gap <= 0:
        return False
    return gap <= max_gap and off_center <= center_tol


def _far_candidate(gap: float, off_center: float, max_gap: float) -> bool:
    """Could this be the OUTER row of a dimension stack on this axis?

    Out beyond the near band, only a value that is essentially centred can be an overall
    dimension. That alone is not enough — see the second pass in ``bind_plate_extent``,
    which also requires the side to carry a near row — but it is what makes a candidate
    worth that second look.
    """
    return max_gap < gap <= FAR_GAP and off_center <= FAR_CENTER_TOL


def bind_plate_extent(
    outline: Box,
    linears: Iterable[PositionedLinear],
    *,
    page: int = 1,
    center_tol: float = CENTER_TOL,
    max_gap: float = MAX_GAP,
    spans: Iterable[Span] | None = None,
    outline_px: tuple[float, float] | None = None,
    side_extent: Box | None = None,
    side_px: tuple[float, float] | None = None,
) -> ExtentBinding:
    """Width from the horizontal band, height from the vertical band, largest wins
    within a band — unless a DIMENSION LINE says otherwise: a span whose ends are the
    outline's edges names that axis by construction, and with a scale from any bound
    span the other axis can be MEASURED from the outline's pixels (``outline_px``).

    ``side_extent`` is the thick ink of the view sharing the primary's rows (the side
    view), normalised; a horizontal span across it names the DEPTH, or the scale measures
    it from ``side_px``. Never raises; an axis with no evidence comes back ``None``."""
    linears = list(linears)
    ox0, oy0, ox1, oy1 = outline
    ow, oh = ox1 - ox0, oy1 - oy0
    if ow < MIN_OUTLINE_SPAN or oh < MIN_OUTLINE_SPAN:
        return ExtentBinding(outline, None, None, 0, ("outline_too_small",))
    ocx, ocy = (ox0 + ox1) / 2.0, (oy0 + oy1) / 2.0

    width_c: list[AxisBinding] = []
    height_c: list[AxisBinding] = []
    #: Sides of the outline that carry a NEAR dimension row, and the candidates that sit
    #: beyond the near band but are centred enough to be an outer row. Both are decided
    #: in a second pass, because whether a far row counts depends on the near ones.
    near_w: set[str] = set()
    near_h: set[str] = set()
    far: list[tuple] = []
    inside = other = 0
    for d in linears:
        if d.page != page:
            continue
        cx, cy = (d.bbox[0] + d.bbox[2]) / 2.0, (d.bbox[1] + d.bbox[3]) / 2.0
        if ox0 <= cx <= ox1 and oy0 <= cy <= oy1:
            inside += 1
            continue
        # How far outside the outline the candidate sits, in units of that axis' span,
        # and how far off the axis' centre — both signed the same way for both axes so
        # one rule reads them. A negative gap means it is not outside on that axis.
        gap_v = (oy0 - cy) / oh if cy < oy0 else (cy - oy1) / oh
        gap_h = (ox0 - cx) / ow if cx < ox0 else (cx - ox1) / ow
        off_h = abs(cx - ocx) / ow
        off_v = abs(cy - ocy) / oh
        if _in_band(gap_v, off_h, center_tol, max_gap):
            side = "above" if cy < oy0 else "below"
            width_c.append(AxisBinding(d.value, d.bbox, d.region_id, side))
            near_w.add(side)
        elif _in_band(gap_h, off_v, center_tol, max_gap):
            side = "left" if cx < ox0 else "right"
            height_c.append(AxisBinding(d.value, d.bbox, d.region_id, side))
            near_h.add(side)
        elif _far_candidate(gap_v, off_h, max_gap) or _far_candidate(gap_h, off_v, max_gap):
            far.append((d, cx, cy, gap_v, gap_h, off_h, off_v))
        else:
            other += 1
    # The outer row of a stack. A drawing puts the OVERALL dimension outside the chain
    # that details it, so the outer row exists only where an inner one does: requiring a
    # near candidate on the SAME SIDE is what separates normaldrawing_1's 1150 — dead
    # centre, 0.67 of the plate's height below it, with the 100|475|475|100 chain row
    # between — from a number that merely happens to sit out there dead centre with
    # nothing between it and the part, which is some other view's or some other axis'.
    for d, cx, cy, gap_v, gap_h, off_h, off_v in far:
        side_w = "above" if cy < oy0 else "below"
        side_h = "left" if cx < ox0 else "right"
        if _far_candidate(gap_v, off_h, max_gap) and side_w in near_w:
            width_c.append(AxisBinding(d.value, d.bbox, d.region_id, side_w))
        elif _far_candidate(gap_h, off_v, max_gap) and side_h in near_h:
            height_c.append(AxisBinding(d.value, d.bbox, d.region_id, side_h))
        else:
            other += 1
    width = max(width_c, key=lambda b: b.value) if width_c else None
    height = max(height_c, key=lambda b: b.value) if height_c else None
    notes = [
        f"width_band={len(width_c)}",
        f"height_band={len(height_c)}",
        f"inside={inside}",
        f"elsewhere={other}",
    ]

    scale: ScaleEstimate | None = None
    depth: AxisBinding | None = None
    bound = bind_spans(spans or [], linears, page=page)
    if bound:
        notes.append(f"spans_bound={len(bound)}")
        # A span from the thin mask is a dimension line the WEIGHT filter vouched for. One
        # from the full-ink fallback passed a geometric test on a sheet where every stroke
        # is heavy, so a part edge satisfies it as readily as a dimension. The two get
        # different powers here, because ranking them differently is not enough: the
        # span-edge rule below ASSIGNS, and an assignment never reaches the resolver where
        # `_EVIDENCE_RANK` would have had its say.
        #
        # Measured 2026-09-06 on normaldrawing_1: an unverified span bound the chain term
        # 475 to the outline's own width, overruling the band's correct 1150 — and the
        # scale that followed then made `height_rejected_vs_scale` throw away the correct
        # 550 as well. One weak span cost both axes.
        verified = [b for b in bound if getattr(b.span, "source", "ink_span") != "ink_span_full"]
        unverified = [b for b in bound if b not in verified]
        if unverified:
            notes.append(f"spans_unverified={len(unverified)}")
        scale = estimate_scale(verified) if verified else None
        # A span whose ends ARE the outline's edges names its axis, whatever the number —
        # but an unverified one may only FILL an axis, never replace what a band read.
        for b in bound:
            sp = b.span
            weak = getattr(sp, "source", "ink_span") == "ink_span_full"
            if sp.axis == "x" and abs(sp.lo - ox0) <= SPAN_EDGE_TOL * ow and abs(sp.hi - ox1) <= SPAN_EDGE_TOL * ow:
                if not weak or width is None:
                    width = AxisBinding(b.value, b.bbox, b.region_id, "span", source=sp.source)
            elif sp.axis == "y" and abs(sp.lo - oy0) <= SPAN_EDGE_TOL * oh and abs(sp.hi - oy1) <= SPAN_EDGE_TOL * oh:
                if not weak or height is None:
                    height = AxisBinding(b.value, b.bbox, b.region_id, "span", source=sp.source)
            elif side_extent is not None and sp.axis == "x":
                sx0, _sy0, sx1, _sy1 = side_extent
                sw = sx1 - sx0
                if sw > 0 and abs(sp.lo - sx0) <= max(SPAN_EDGE_TOL * sw, 0.005) and abs(sp.hi - sx1) <= max(SPAN_EDGE_TOL * sw, 0.005):
                    if not weak or depth is None:
                        depth = AxisBinding(b.value, b.bbox, b.region_id, "span", source=sp.source)
    # An unverified span is still the best thing on a sheet where nothing was read — it
    # just must not outrank something that was. Measured: complex_drawing_1 has neither
    # axis read, and the fallback's scale takes it from 65.3 % to 44.1 %.
    if scale is None and width is None and height is None and bound:
        weak_scale = estimate_scale([b for b in bound if b not in verified])
        if weak_scale is not None:
            scale = weak_scale
            notes.append("scale_from_unverified_spans")

    # A scale needs only ONE length and the pixels it spans. When no dimension LINE was
    # bound (a scan whose thin lines the detector cannot see — spans=0 on three of the
    # five customer sheets), a bound axis and the outline's own pixels are the same
    # measurement taken from the other end, and they let the other axis be MEASURED
    # rather than guessed. Measured on normaldrawing_1 (2026-09-05): the plate's height
    # dimensions are rotated text the OCR never returns, so without this the axis binds
    # to whatever callout happens to sit beside the part — it bound the 13 of a phi-13.
    # It is recorded as `cv`, below any number that was actually read, because it is a
    # measurement off the page and not a value the drawing states.
    if scale is None and outline_px is not None:
        pw, ph = outline_px
        derived = 0.0
        for axis, px in ((width, pw), (height, ph)):
            if axis is not None and axis.side != "measured" and px > 0 and axis.value > 0:
                derived = px / axis.value
                break
        if derived > 0:
            scale = ScaleEstimate(px_per_mm=derived, support=1, outliers=())
            notes.append("scale_from_bound_axis")
    if scale is not None and scale.px_per_mm > 0 and outline_px is not None:
        pw, ph = outline_px
        if width is None and pw > 0:
            width = AxisBinding(round(pw / scale.px_per_mm, 1), outline, None, "measured", source="cv")
            notes.append("width_measured_from_scale")
        if height is None and ph > 0:
            height = AxisBinding(round(ph / scale.px_per_mm, 1), outline, None, "measured", source="cv")
            notes.append("height_measured_from_scale")
        # A bound axis that disagrees with the pixels at this scale is RECORDED, not
        # overruled — the silhouette check is the gate on that. The exception is a gross
        # disagreement, which is not a disagreement about a value but evidence that the
        # value dimensions something else; there the axis falls back to the measurement,
        # ranked `cv`, rather than standing on a number that cannot be its own.
        for name, axis, px in (("width", width, pw), ("height", height, ph)):
            if axis is None or axis.side == "measured" or px <= 0 or axis.value <= 0:
                continue
            predicted = px / scale.px_per_mm
            if predicted <= 0:
                continue
            if max(predicted / axis.value, axis.value / predicted) > GROSS_SCALE_FACTOR:
                notes.append(f"{name}_rejected_vs_scale:{axis.value}_vs_{predicted:.1f}")
                measured = AxisBinding(
                    round(predicted, 1), outline, None, "measured", source="cv"
                )
                if name == "width":
                    width = measured
                else:
                    height = measured
            elif abs(predicted - axis.value) > 0.05 * max(predicted, axis.value):
                notes.append(f"{name}_disagrees_with_scale:{axis.value}_vs_{predicted:.1f}")
    if side_extent is not None:
        _sx0, sy0, _sx1, sy1 = side_extent
        agrees = abs((sy1 - sy0) - oh) <= 0.05 * oh
        notes.append("side_view_height_agrees" if agrees else "side_view_height_disagrees")
        if depth is None and scale is not None and scale.px_per_mm > 0 and side_px is not None and side_px[0] > 0:
            depth = AxisBinding(round(side_px[0] / scale.px_per_mm, 1), side_extent, None, "measured", source="cv")
            notes.append("depth_measured_from_scale")
    return ExtentBinding(outline, width, height, len(width_c) + len(height_c), tuple(notes), scale, depth)


def _norm_box(
    bbox: Iterable[float], page_px: tuple[float, float], scale: float
) -> Box | None:
    """``bbox`` in ``scale`` units per pixel → normalised page coords, or None."""
    try:
        x0, y0, x1, y1 = (float(v) for v in list(bbox)[:4])
    except (TypeError, ValueError):
        return None
    pw, ph = float(page_px[0]) * scale, float(page_px[1]) * scale
    if pw <= 0 or ph <= 0:
        return None
    box = (x0 / pw, y0 / ph, x1 / pw, y1 / ph)
    if any(v < -0.02 or v > _MAX_NORM for v in box):
        return None
    if box[2] < box[0] or box[3] < box[1]:
        return None
    return box


def positioned_linears(
    dims: Iterable[Any],
    page_px: tuple[float, float],
    *,
    units_per_px: float = 1.0,
) -> list[PositionedLinear]:
    """Every linear dimension that carries a bbox, normalised to the page.

    ``units_per_px`` is the bbox's unit per rendered pixel — ``72/dpi`` for a PDF whose
    regions are in PDF points and whose page was rendered at ``dpi``; ``1`` for an image
    the OCR read directly. The units are not always knowable up front (an image uploaded
    as-is, a PDF whose regions came from the direct OCR path), so a bbox that does not
    fit the page under the stated convention is tried as pixels before it is dropped.
    Dropping is the honest outcome for a bbox that fits neither: it positions nothing.
    """
    out: list[PositionedLinear] = []
    for d in dims:
        get = d.get if isinstance(d, dict) else (lambda k, _d=d: getattr(_d, k, None))
        if str(get("kind") or "") != "linear":
            continue
        bbox = get("bbox")
        if not bbox:
            continue
        try:
            value = float(get("value"))
        except (TypeError, ValueError):
            continue
        if value <= 0:
            continue
        box = _norm_box(bbox, page_px, units_per_px)
        if box is None and units_per_px != 1.0:
            box = _norm_box(bbox, page_px, 1.0)
        if box is None:
            continue
        try:
            page = max(1, int(get("page") or 1))
        except (TypeError, ValueError):
            page = 1
        rid = get("region_id")
        out.append(PositionedLinear(value=value, bbox=box, page=page, region_id=str(rid) if rid else None))
    return out
