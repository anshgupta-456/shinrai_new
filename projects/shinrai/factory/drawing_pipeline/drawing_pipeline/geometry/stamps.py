"""§6.5 — 印鑑/出図 hanko stamps are their own class, not a hole.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A round hanko is a circle, and every circle producer in `holes.py` will
find it (measured: 28 of 151 drawings, 18.5%). A generic small-blob
filter does not catch a 20 mm stamp, so this is a named class with its
own evidence — colour, position and size — never a deletion. Holes are
never dropped from the pool here: this module only tags which of the
already-fit holes carry stamp evidence, so a wrongly-flagged real hole
stays reachable by every downstream consumer that ignores the flag.

Colour: 朱肉 (vermillion stamp ink) is red-dominant. Position: a hanko
sits in the signature/date field, conventionally the lower or trailing
edge of the sheet, not mid-field. Size: a hanko is 15-25 mm — at the
render DPI fixed tree-wide (200, never changed — §4.1) that is a known
pixel radius band with no calibration input required. None of the three
signals alone decides; `score` counts how many fired.

**COLOUR IS NECESSARY, size and position only corroborate.** MEASURED on
`452-KS-452` page 1: with any two of three sufficient, this module
returned **132 stamp candidates on one sheet**, every one of them
`(corner_zone, stamp_range)` with `red_fraction` exactly **0.000**. The
sheet is a monochrome fax with no red ink anywhere, and `holes.py` hands
this module 2963 circles, so "hanko-sized, near the title block" alone
describes a hundred pieces of noise. A 朱肉 seal is red; that is the
signal that identifies it.

The cost is stated rather than hidden: a stamp faxed in monochrome is
NOT detectable here, and will not be until the template matcher exists
(no hanko template assets in this tree). Detecting nothing on such a
page is the correct answer; asserting 132 stamps is not.
"""
from __future__ import annotations

import numpy as np

RENDER_DPI = 200.0
MM_PER_INCH = 25.4
PX_PER_MM = RENDER_DPI / MM_PER_INCH
STAMP_DIAMETER_MM = (15.0, 25.0)
STAMP_RADIUS_PX = (
    STAMP_DIAMETER_MM[0] * PX_PER_MM / 2.0,
    STAMP_DIAMETER_MM[1] * PX_PER_MM / 2.0,
)
CORNER_FRACTION = 0.28
RED_FRACTION_THRESHOLD = 0.12
SCORE_THRESHOLD = 2


def _as_rgb(rgb):
    img = np.asarray(rgb)
    return img[..., :3] if img.ndim == 3 else np.repeat(img[..., None], 3, axis=2)


RING_PAD_PX = 6.0


def _window(shape, center, radius):
    """The ring lives in the circle's own bounding box. Building the
    distance field over the WHOLE PAGE for each circle cost 175 s on one
    real page — 2963 circles x a 2358x1695 grid is 11.8 billion element
    operations for a band a few hundred pixels wide."""
    h, w = shape[:2]
    pad = radius + RING_PAD_PX + 1.0
    x0 = max(int(center[0] - pad), 0)
    y0 = max(int(center[1] - pad), 0)
    x1 = min(int(center[0] + pad) + 1, w)
    y1 = min(int(center[1] + pad) + 1, h)
    return x0, y0, x1, y1


def _red_fraction(rgb, center, radius):
    img = _as_rgb(rgb)
    x0, y0, x1, y1 = _window(img.shape, center, radius)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    dist = np.hypot(xx - center[0], yy - center[1])
    band = (dist >= max(radius - RING_PAD_PX, 0.0)) & (dist <= radius + RING_PAD_PX)
    pixels = img[y0:y1, x0:x1][band].astype(float)
    return _FRACTION[pixels.shape[0] > 0](pixels)


def _fraction_of(pixels):
    red, green, blue = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    red_dominant = (red > green + 30.0) & (red > blue + 30.0)
    return float(np.count_nonzero(red_dominant)) / float(pixels.shape[0])


_FRACTION = {True: _fraction_of, False: lambda _p: 0.0}


def _position_zone(center, shape):
    h, w = shape[:2]
    near_right = center[0] > w * (1.0 - CORNER_FRACTION)
    near_bottom = center[1] > h * (1.0 - CORNER_FRACTION)
    return {True: "corner_zone", False: "field"}[bool(near_right or near_bottom)]


def _diameter_class(radius_px):
    lo, hi = STAMP_RADIUS_PX
    return {True: "stamp_range", False: "other"}[bool(lo <= radius_px <= hi)]


def _score(red_fraction, zone, size_class):
    return int(red_fraction >= RED_FRACTION_THRESHOLD) + int(zone == "corner_zone") + int(
        size_class == "stamp_range"
    )


def _cheap_signals(hole, shape):
    center = tuple(map(float, hole["center"]))
    radius = float(hole["radius_px"])
    return center, radius, _position_zone(center, shape), _diameter_class(radius)


def _looked_at(hole, rgb, shape):
    center, radius, zone, size_class = _cheap_signals(hole, shape)
    return _record(hole, zone, size_class, _red_fraction(rgb, center, radius))


def _too_weak(hole, _rgb, shape):
    """Two of three signals are required, so a circle that is neither
    stamp-sized nor in the signature field cannot reach the threshold on
    colour alone. `red_fraction` is None rather than 0.0 because it was
    not measured — and these records are filtered out regardless."""
    _center, _radius, zone, size_class = _cheap_signals(hole, shape)
    return _record(hole, zone, size_class, None)


def _record(hole, zone, size_class, red_fraction):
    red = (red_fraction or 0.0) >= RED_FRACTION_THRESHOLD
    corroborated = int(zone == "corner_zone") + int(size_class == "stamp_range") >= 1
    score = _score(red_fraction or 0.0, zone, size_class)
    return {
        "id": hole["id"],
        "type": "stamp_candidate",
        "red_fraction": {True: None, False: round(red_fraction or 0.0, 4)}[red_fraction is None],
        "position_zone": zone,
        "diameter_class": size_class,
        "score": score,
        "red_ink": red,
        "stamp_candidate": bool(red and corroborated),
    }


_EVIDENCE = {True: _looked_at, False: _too_weak}


def _evidence(hole, rgb, shape):
    """Colour is only measured where it could matter: a circle with
    neither corroborating signal cannot be a candidate however red it is,
    so its pixels are never touched."""
    _center, _radius, zone, size_class = _cheap_signals(hole, shape)
    cheap = int(zone == "corner_zone") + int(size_class == "stamp_range")
    return _EVIDENCE[cheap >= 1](hole, rgb, shape)


def _has_geometry(hole):
    return "center" in hole and "radius_px" in hole


def _scan(holes, rgb):
    shape = np.asarray(rgb).shape
    candidates = tuple(_evidence(hole, rgb, shape) for hole in holes if _has_geometry(hole))
    return tuple(item for item in candidates if item["stamp_candidate"])


_SCAN = {True: _scan, False: lambda _holes, _rgb: ()}


def measure(holes=(), rgb=None):
    """No colour channel is the empty set — the same shape as a missing
    weight file or a down engine, never a guess from size alone."""
    return _SCAN[rgb is not None](holes, rgb)


__all__ = ["measure", "STAMP_RADIUS_PX", "RED_FRACTION_THRESHOLD", "SCORE_THRESHOLD"]
