"""§6.5 / R6 — `□101.6×370` is a rectangular aperture, not a hole.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The corpus report is blunt: *"a rectangular aperture, not a hole — a
different primitive."* Every circle producer in `holes.py` will fit
SOMETHING to a square cutout and hand back a diameter, and `slots.py`
only speaks obround. Neither can say `XL × YL`, which is the shape the
CAM record needs (§9.0.3 R1).

Shape comes from the minimum-area rectangle, and one measurement
separates the three primitives with no tuned filter:

    fill = contour area / min-area-rect area

    ~1.00  four corners   → rectangle (square when the sides match)
    ~1.00  more corners   → rounded_rect, the filleted cutout
    ~0.85  more corners   → an obround — `slots.py` owns it
    ~0.785 more corners   → a circle — `holes.py` owns it (π/4, exactly)

A circle can therefore never be reported here as a rectangle: π/4 sits
below the fill floor by construction, not by luck. Measured on a drawn
ring: 0.787.

**The part's own outline is the trap.** On a line drawing every drawn
ring yields a contour PAIR, and the plate's ring measures fill 0.999
with four corners — identical to a cutout by every shape test there is.
Contour hierarchy does not separate them either: on a line drawing the
plate's interior has a parent, and on a filled sheet the aperture does.
So the discriminator is CONTAINMENT — a cutout is a ring that lies
strictly inside the picked outline and is a fraction of its area. With
no outline there is nothing to be inside, and the answer is the empty
set rather than a plate reported as a hole in itself.
"""
from __future__ import annotations

import numpy as np

RECT_FILL_MIN = 0.90
MIN_SIDE_PX = 8.0
SQUARE_TOL = 0.08
OUTLINE_AREA_MAX_FRACTION = 0.5
PAIR_CENTER_TOL_PX = 3.0
PAIR_SIZE_TOL_PX = 12.0


def _ring_of(outline):
    pts = outline.get("points") if isinstance(outline, dict) else outline
    return tuple((float(x), float(y)) for x, y in (pts or ()))


def _rect_of(contour):
    import cv2

    (cx, cy), (width, height), angle = cv2.minAreaRect(contour)
    box_area = float(width) * float(height)
    fill = float(cv2.contourArea(contour)) / max(box_area, 1e-9)
    peri = cv2.arcLength(contour, True)
    corners = len(cv2.approxPolyDP(contour, 0.02 * peri, True))
    return {
        "center": (float(cx), float(cy)),
        "width_px": float(width),
        "height_px": float(height),
        "angle": float(angle),
        "fill_ratio": fill,
        "corners": corners,
        "area_px": box_area,
    }


def _rectangular(item):
    return item["fill_ratio"] >= RECT_FILL_MIN and min(item["width_px"], item["height_px"]) >= MIN_SIDE_PX


def _same_ring(a, b):
    """A drawn ring's inner and outer contours: one centre, sizes apart
    by twice the line weight."""
    return (
        float(np.hypot(a["center"][0] - b["center"][0], a["center"][1] - b["center"][1]))
        <= PAIR_CENTER_TOL_PX
        and abs(a["width_px"] - b["width_px"]) <= PAIR_SIZE_TOL_PX
        and abs(a["height_px"] - b["height_px"]) <= PAIR_SIZE_TOL_PX
    )


def _mean_pair(group):
    """The midline of the drawn stroke — the same convention Taubin gives
    a circle fit over a drawn ring."""
    first = max(group, key=lambda item: item["area_px"])
    return {
        **first,
        "width_px": float(np.mean([item["width_px"] for item in group])),
        "height_px": float(np.mean([item["height_px"] for item in group])),
        "fill_ratio": float(np.mean([item["fill_ratio"] for item in group])),
        "corners": min(item["corners"] for item in group),
    }


def _merge(items):
    groups = []
    for item in sorted(items, key=lambda entry: -entry["area_px"]):
        hit = tuple(group for group in groups if _same_ring(group[0], item))
        {True: lambda: groups.append([item]), False: lambda: hit[0].append(item)}[len(hit) == 0]()
    return tuple(_mean_pair(group) for group in groups)


def _shape_of(item):
    square = abs(item["width_px"] - item["height_px"]) / max(
        item["width_px"], item["height_px"], 1e-9
    ) <= SQUARE_TOL
    rect = {True: "square", False: "rectangle"}[square]
    return {True: rect, False: "rounded_rect"}[item["corners"] == 4]


def _inside(item, poly, outline_area):
    from shapely.geometry import Point

    return (
        bool(poly.contains(Point(item["center"])))
        and item["area_px"] <= OUTLINE_AREA_MAX_FRACTION * outline_area
    )


def _emit(item):
    return {
        "kind": "cutout",
        "shape": _shape_of(item),
        "center": item["center"],
        "width_px": item["width_px"],
        "height_px": item["height_px"],
        "angle": item["angle"],
        "fill_ratio": round(item["fill_ratio"], 4),
        "producer": "aperture_minrect",
        "status": "proposed",
    }


def _scan(binary, ring):
    import cv2
    from shapely.geometry import Polygon

    poly = Polygon(ring)
    outline_area = float(poly.area)
    ink = (np.asarray(binary) < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    shaped = tuple(filter(_rectangular, (_rect_of(contour) for contour in contours)))
    return tuple(
        _emit(item) for item in _merge(shaped) if _inside(item, poly, outline_area)
    )


_SCAN = {True: _scan, False: lambda _b, _r: ()}


def measure(binary=None, outline=None):
    ring = _ring_of(outline)
    return _SCAN[binary is not None and len(ring) >= 3](binary, ring)


__all__ = ["measure", "RECT_FILL_MIN", "MIN_SIDE_PX", "OUTLINE_AREA_MAX_FRACTION"]
