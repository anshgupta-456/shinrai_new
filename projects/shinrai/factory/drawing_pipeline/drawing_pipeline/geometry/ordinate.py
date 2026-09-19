"""§6.4 🔴 / R4 — ordinate dimensioning: one datum, absolute offsets.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Measured: **25 drawings, 16.6 %**. One customer dimensions everything
from a single datum edge instead of in chains — a column of values all
measured from the same origin, with no chain to sum and no span between
neighbours. Every chain-based mechanism in this tree (`perimeter_holes`'
sum-to-a-side, §6.4's span binding, §6.8's chain reading) silently finds
NOTHING on those sheets. Silently is the problem: they do not fail, they
return empty, and an empty result reads exactly like a clean drawing
with no dimensions on it.

The datum is not guessed. It is the coordinate that **several spans
share an endpoint with** — the shared extension line at one edge, which
is what ordinate dimensioning draws. Two spans meeting at a point is a
corner; three or more is a datum, so `MIN_ORDINATE_SPANS` is 3.

Because every value shares one origin, `offset_px = px_per_mm × value_mm`
holds EXACTLY with no intercept — so the scale falls out of a
through-origin least-squares fit over the whole column at once, and its
residual is a real measure of whether this sheet is ordinate-dimensioned
at all. A chain-dimensioned sheet that happens to have three spans near
one edge produces a bad fit and a low confidence, and loses scale.py's
argmax to the span binding that was always going to win there.

Offsets map straight onto the CAM record's `offsetX` / `offsetY`
(§9.0.3 R1); `offsets()` is that arithmetic and nothing more. This
module writes no millimetre onto a feature — Stage 4 binds.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.scale import DIM

DATUM_TOL_PX = 3.0
MIN_ORDINATE_SPANS = 3
AXES = {"x": 0, "y": 1}


def _ends(span):
    return (np.asarray(span[0], dtype=float), np.asarray(span[1], dtype=float))


def _along(span, index):
    """Predominantly parallel to this axis — a reduction, not a tuned angle."""
    p0, p1 = _ends(span)
    delta = np.abs(p1 - p0)
    return float(delta[index]) > float(delta[1 - index])


def _axis_spans(spans, index):
    return tuple(span for span in spans if _along(span, index))


def _coords(spans, index):
    return tuple(float(end[index]) for span in spans for end in _ends(span))


def _support(spans, index, value):
    return tuple(
        span
        for span in spans
        if min(abs(float(end[index]) - value) for end in _ends(span)) <= DATUM_TOL_PX
    )


def _best_datum(spans, index):
    scored = tuple(
        (len(_support(spans, index, value)), value) for value in _coords(spans, index)
    )
    return (tuple(sorted(scored, reverse=True)) + ((0, 0.0),))[0]


def _free_end(span, index, value):
    p0, p1 = _ends(span)
    near, far = sorted((p0, p1), key=lambda end: abs(float(end[index]) - value))
    del near
    return far


def _text(region):
    return region.get("normalized_text") or region.get("text") or ""


def _center(region):
    box = region.get("bbox")
    return np.array(((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0), dtype=float)


def _boxed(regions):
    return tuple(
        region for region in regions if len(region.get("bbox") or ()) == 4
    )


def _nearest(regions, point):
    ranked = tuple(sorted(regions, key=lambda region: float(np.linalg.norm(_center(region) - point))))
    return (ranked + (None,))[0]


def _value_of(region):
    match = DIM.search(_text(region)) if region is not None else None
    return float(match.group(1)) if match is not None else None


def _reading(span, index, value, regions):
    p0, p1 = _ends(span)
    far = _free_end(span, index, value)
    region = _nearest(regions, (p0 + p1) / 2.0)
    mm = _value_of(region)
    return _READING[mm is not None and mm > 0.0](span, index, value, far, region, mm)


def _emit_reading(span, index, value, far, region, mm):
    del span
    return {
        "axis": tuple(AXES)[index],
        "offset_px": float(far[index]) - value,
        "value_mm": mm,
        "at_px": tuple(map(float, far)),
        "ocr_ref": region.get("id") or _text(region),
    }


_READING = {True: _emit_reading, False: lambda *_a: None}


def _fit_scale(readings):
    """Through the origin: every value shares the datum, so there is no
    intercept to fit and fitting one would invent a second datum."""
    px = np.array([abs(row["offset_px"]) for row in readings], dtype=float)
    mm = np.array([row["value_mm"] for row in readings], dtype=float)
    denom = float(np.dot(mm, mm))
    return _FIT[denom > 0.0](px, mm, denom)


def _slope(px, mm, denom):
    slope = float(np.dot(mm, px) / denom)
    predicted = slope * mm
    spread = float(np.max(px)) or 1.0
    residual_pct = float(np.sqrt(np.mean((px - predicted) ** 2)) / spread * 100.0)
    return {"px_per_mm": slope, "residual_pct": residual_pct}


_FIT = {True: _slope, False: lambda *_a: {"px_per_mm": None, "residual_pct": None}}


def _confidence(fit, support):
    """A bad through-origin fit means this sheet is not ordinate-dimensioned.
    It then loses scale.py's argmax instead of being rejected by a gate."""
    residual = fit.get("residual_pct")
    # `residual or 100.0` would read a PERFECT fit (0.0, falsy) as the worst
    # possible one and hand every exact ordinate sheet a confidence of zero —
    # registered, reached, and guaranteed to lose the argmax.
    scaled = {True: 100.0, False: float(residual)}[residual is None]
    penalty = min(scaled / 100.0, 1.0)
    return round(max(0.0, 0.85 - penalty) * min(support / 5.0, 1.0), 4)


def _axis_result(spans, index, regions):
    count, value = _best_datum(spans, index)
    supporting = _support(spans, index, value)
    readings = tuple(filter(None, (_reading(span, index, value, regions) for span in supporting)))
    return _AXIS[count >= MIN_ORDINATE_SPANS and len(readings) >= MIN_ORDINATE_SPANS](
        index, value, supporting, readings
    )


def _emit_axis(index, value, supporting, readings):
    fit = _fit_scale(readings)
    return {
        "axis": tuple(AXES)[index],
        "datum_px": value,
        "spans_agreeing": len(supporting),
        "readings": readings,
        "px_per_mm": fit["px_per_mm"],
        "residual_pct": fit["residual_pct"],
        "confidence": _confidence(fit, len(readings)),
        "source": "ordinate_datum",
        "evidence": tuple(row["ocr_ref"] for row in readings),
    }


_AXIS = {True: _emit_axis, False: lambda *_a: None}


def measure(ocr_regions=(), *, spans=()):
    regions = _boxed(ocr_regions)
    found = tuple(
        filter(
            None,
            (
                _axis_result(_axis_spans(spans, index), index, regions)
                for index in AXES.values()
            ),
        )
    )
    return {"datums": found}


def scale_candidate(measured):
    """The best-fitting axis, shaped for `scale.read`'s argmax pool."""
    usable = tuple(
        item
        for item in measured.get("datums") or ()
        if item.get("px_per_mm") is not None and item["px_per_mm"] > 0.0
    )
    return _CANDIDATE[len(usable) > 0](usable)


def _best_candidate(usable):
    best = max(usable, key=lambda item: item["confidence"])
    return {
        "px_per_mm": best["px_per_mm"],
        "source": "ordinate_datum",
        "confidence": best["confidence"],
        "evidence": best["evidence"],
        "spans_agreeing": best["spans_agreeing"],
        "residual_pct": best["residual_pct"],
        "axis": best["axis"],
        "datum_px": best["datum_px"],
    }


_CANDIDATE = {True: _best_candidate, False: lambda _u: {"px_per_mm": None, "source": None}}


def offsets(datum, features=(), px_per_mm=None):
    """§9.0.3 R1 — a feature's absolute offset from the datum, which IS
    the CAM record's offsetX / offsetY. Pixels always; millimetres only
    when a scale exists, never from a nearby number."""
    index = AXES[datum["axis"]]
    return tuple(
        _offset_row(feature, index, float(datum["datum_px"]), px_per_mm)
        for feature in features
        if feature.get("center") is not None
    )


def _offset_row(feature, index, origin, px_per_mm):
    delta = float(np.asarray(feature["center"], dtype=float)[index]) - origin
    return {
        "id": feature.get("id"),
        "axis": tuple(AXES)[index],
        "offset_px": delta,
        "offset_mm": _MM[px_per_mm is not None and px_per_mm > 0.0](delta, px_per_mm),
    }


_MM = {True: lambda delta, ppm: delta / ppm, False: lambda *_a: None}


__all__ = ["measure", "offsets", "scale_candidate", "DATUM_TOL_PX", "MIN_ORDINATE_SPANS"]
