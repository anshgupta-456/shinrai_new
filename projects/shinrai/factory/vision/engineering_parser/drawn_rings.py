"""Holes read as the small round marks the page draws, wherever the model did not place them.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. On a photographed sheet the model places no holes, the Hough circle detector (tuned for rings a
hundredth of the page across) sees none, and fitting the stated diameters as rings finds the HAND-DRAWN
loops people put around a hole better than the hole. MEASURED 2026-10-24 on a photographed saddle: the
printed hole symbol is NOT drawn to the hole's diameter (about 9 mm across for a 13 mm hole), so a ring
of the stated size is the wrong thing to look for. What every printed hole shares is its shape: a small
round mark with a solid centre dot, a lighter band around the centre and empty paper around it.

WHAT. Hough candidates over a radius range that scales with the plate, kept only when they have that
shape. The marks give POSITIONS; the diameters come from the sheet's text, and the caller says so when
it had to assume one.

TRUST. Positions are measurements and are marked ``ink_measured`` by the caller.
"""
from __future__ import annotations

import os
from pathlib import Path

from engineering_parser.ink_frame import InkFrame, np

try:  # pragma: no cover -- the image libraries are optional in some environments
    import cv2
except Exception:  # noqa: BLE001
    cv2 = None


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


#: Mark radius range, as shares of the plate's shorter side in pixels.
R_MIN_FRAC = _num("FACTORY_HOLE_MARK_R_MIN", 0.006)
R_MAX_FRAC = _num("FACTORY_HOLE_MARK_R_MAX", 0.03)
#: Ink share of the innermost fifth of the radius (a printed hole has a solid centre dot), of the band
#: around it (lighter than solid) and of the surrounding annulus (empty paper). MEASURED on a
#: photographed sheet: real marks 1.0 for the dot; a laser-pierce circle, a handwritten loop and a stray
#: blob 0.5 to 0.89.
DOT_MIN = _num("FACTORY_HOLE_MARK_DOT_MIN", 0.95)
BAND_MAX = _num("FACTORY_HOLE_MARK_BAND_MAX", 0.92)
ANNULUS_MAX = _num("FACTORY_HOLE_MARK_ANNULUS_MAX", 0.25)
HOUGH_ACCUMULATOR = _num("FACTORY_HOLE_MARK_ACC", 18.0)


def _recentre(ink, x: int, y: int, r: int) -> tuple[int, int]:
    """The accumulator's centre is a pixel or two off; the mark's own dot says where its centre is.

    Bounded on purpose: only the core is looked at and the move is a fifth of the radius at most, so a
    stroke of text near a candidate cannot drag it onto itself and then pass for a dot."""
    ya, xa = max(0, y - r), max(0, x - r)
    sub = ink[ya:y + r + 1, xa:x + r + 1]
    gy, gx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
    core = sub & (np.hypot(gy - (y - ya), gx - (x - xa)) <= 0.3 * r)
    yy, xx = np.nonzero(core)
    if yy.size == 0:
        return x, y
    nx, ny = int(round(xa + xx.mean())), int(round(ya + yy.mean()))
    return (nx, ny) if (nx - x) ** 2 + (ny - y) ** 2 <= (0.2 * r) ** 2 else (x, y)


def find_hole_marks(image: Path, frame: InkFrame, plate_mm: tuple[float, float]) -> list[tuple[float, float]]:
    """``[(x_mm, y_mm)]`` of every printed hole mark inside the plate."""
    if cv2 is None or np is None:
        return []
    gray = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return []
    w_mm, h_mm = plate_mm
    x0, y0 = int(round(frame.tx)), int(round(frame.ty - frame.sy * h_mm))
    x1, y1 = int(round(frame.tx + frame.scale * w_mm)), int(round(frame.ty))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(gray.shape[1], x1), min(gray.shape[0], y1)
    crop = gray[y0:y1, x0:x1]
    if crop.size == 0:
        return []
    short = float(min(crop.shape[:2]))
    ink = cv2.adaptiveThreshold(crop, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 81, 15) > 0
    found = cv2.HoughCircles(
        cv2.medianBlur(crop, 5), cv2.HOUGH_GRADIENT, dp=1, minDist=max(10.0, 0.012 * short), param1=100,
        param2=HOUGH_ACCUMULATOR, minRadius=max(4, int(R_MIN_FRAC * short)), maxRadius=max(6, int(R_MAX_FRAC * short)),
    )
    if found is None:
        return []
    kept: list[tuple[float, float, float]] = []
    for cx, cy, r in np.asarray(found).reshape(-1, 3):
        r = max(3, int(round(r)))
        x, y = _recentre(ink, int(round(cx)), int(round(cy)), r)
        pad = int(2.2 * r)
        xa, ya = max(0, x - pad), max(0, y - pad)
        sub = ink[ya:y + pad, xa:x + pad]
        yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
        d = np.hypot(xx - (x - xa), yy - (y - ya))
        dot = sub[d <= 0.2 * r].mean()
        band = sub[(d > 0.35 * r) & (d < 0.7 * r)].mean()
        annulus = sub[(d > 1.4 * r) & (d <= 2.0 * r)].mean()
        if dot < DOT_MIN or band > BAND_MAX or annulus > ANNULUS_MAX:
            continue
        if any((x - kx) ** 2 + (y - ky) ** 2 < (0.8 * max(r, kr)) ** 2 for kx, ky, kr in kept):
            continue
        kept.append((x, y, r))
    out = []
    for x, y, _r in kept:
        out.append((float((x0 + x - frame.tx) / frame.scale), float((frame.ty - (y0 + y)) / frame.sy)))
    return sorted(out)
