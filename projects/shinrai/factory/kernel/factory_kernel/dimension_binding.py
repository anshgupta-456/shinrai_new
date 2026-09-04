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
    inside = other = 0
    for d in linears:
        if d.page != page:
            continue
        cx, cy = (d.bbox[0] + d.bbox[2]) / 2.0, (d.bbox[1] + d.bbox[3]) / 2.0
        if ox0 <= cx <= ox1 and oy0 <= cy <= oy1:
            inside += 1
            continue
        in_h_band = abs(cx - ocx) <= center_tol * ow and (
            oy0 - max_gap * oh <= cy < oy0 or oy1 < cy <= oy1 + max_gap * oh
        )
        in_v_band = abs(cy - ocy) <= center_tol * oh and (
            ox0 - max_gap * ow <= cx < ox0 or ox1 < cx <= ox1 + max_gap * ow
        )
        if in_h_band:
            width_c.append(AxisBinding(d.value, d.bbox, d.region_id, "above" if cy < oy0 else "below"))
        elif in_v_band:
            height_c.append(AxisBinding(d.value, d.bbox, d.region_id, "left" if cx < ox0 else "right"))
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
        scale = estimate_scale(bound)
        # A span whose ends ARE the outline's edges names its axis, whatever the number.
        for b in bound:
            s = b.span
            if s.axis == "x" and abs(s.lo - ox0) <= SPAN_EDGE_TOL * ow and abs(s.hi - ox1) <= SPAN_EDGE_TOL * ow:
                width = AxisBinding(b.value, b.bbox, b.region_id, "span", source="ink_span")
            elif s.axis == "y" and abs(s.lo - oy0) <= SPAN_EDGE_TOL * oh and abs(s.hi - oy1) <= SPAN_EDGE_TOL * oh:
                height = AxisBinding(b.value, b.bbox, b.region_id, "span", source="ink_span")
            elif side_extent is not None and s.axis == "x":
                sx0, _sy0, sx1, _sy1 = side_extent
                sw = sx1 - sx0
                if sw > 0 and abs(s.lo - sx0) <= max(SPAN_EDGE_TOL * sw, 0.005) and abs(s.hi - sx1) <= max(SPAN_EDGE_TOL * sw, 0.005):
                    depth = AxisBinding(b.value, b.bbox, b.region_id, "span", source="ink_span")
    if scale is not None and scale.px_per_mm > 0 and outline_px is not None:
        pw, ph = outline_px
        if width is None and pw > 0:
            width = AxisBinding(round(pw / scale.px_per_mm, 1), outline, None, "measured", source="cv")
            notes.append("width_measured_from_scale")
        if height is None and ph > 0:
            height = AxisBinding(round(ph / scale.px_per_mm, 1), outline, None, "measured", source="cv")
            notes.append("height_measured_from_scale")
        # A bound axis that disagrees with the pixels at this scale is recorded,
        # not overruled: the silhouette check is the gate on that.
        for name, axis, px in (("width", width, pw), ("height", height, ph)):
            if axis is not None and axis.side != "measured" and px > 0:
                predicted = px / scale.px_per_mm
                if abs(predicted - axis.value) > 0.05 * max(predicted, axis.value):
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
