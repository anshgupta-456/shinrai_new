"""A circular cut-out read from the arc the page draws, using the radii the sheet prints.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A saddle's large arc is most of its material, and the dimension stack that places its centre
(`factory_kernel.arc_relief`) is often the part the OCR cannot read: rotated numbers, a photographed
sheet. The sheet still prints the radius (``R551``) and DRAWS the arc, so the page can place it: the
centre is where a circle of the printed radius lies along ink.

WHAT. For each printed radius a coarse-then-fine search over centres finds where a circle of that
radius, restricted to the part of it inside the plate, lies on ink. A sheet often draws TWO concentric
arcs (the cut and a reference offset from it). They share a centre, so the centre is fitted to all of
them together, and the cut is the one drawn with the heavier line (outline weight beats construction
weight). When the weights do not differ clearly nothing is chosen: a wrong radius cuts the wrong amount.

TRUST. Radii are the sheet's; the page only decides where. The result is a measurement and says so.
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


#: A circle must lie on ink along this share of its in-plate length to be drawn.
MIN_COVER = _num("FACTORY_ARC_INK_MIN_COVER", 0.9)
#: ...within this many pixels loosely (the search) and tightly (the choice between concentric arcs).
LOOSE_PX = _num("FACTORY_ARC_INK_LOOSE_PX", 4.0)
TIGHT_PX = _num("FACTORY_ARC_INK_TIGHT_PX", 1.5)
#: The in-plate part of the circle must be at least this many samples of 360 (a corner radius is not a cut).
MIN_SAMPLES = int(_num("FACTORY_ARC_INK_MIN_SAMPLES", 40))
#: Fully scored once the in-plate arc has this many samples.
FULL_SAMPLES = int(_num("FACTORY_ARC_INK_FULL_SAMPLES", 120))
#: Radii below this share of the plate's shorter side are corner radii, not cut-outs.
MIN_R_FRAC = _num("FACTORY_ARC_INK_MIN_R_FRAC", 0.1)
#: The heavier of two concentric arcs wins only if its stroke is this much thicker.
WEIGHT_MARGIN = _num("FACTORY_ARC_INK_WEIGHT_MARGIN", 1.08)
#: Coarse step of the centre search, millimetres.
STEP_MM = _num("FACTORY_ARC_INK_STEP_MM", 6.0)


class _Sheet:
    def __init__(self, image: Path, frame: InkFrame, plate_mm: tuple[float, float]) -> None:
        w, h = plate_mm
        self.w, self.h, self.frame = w, h, frame
        gray = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
        self.ok = gray is not None
        if not self.ok:
            return
        x0, y0 = int(round(frame.tx)), int(round(frame.ty - frame.sy * h))
        x1, y1 = int(round(frame.tx + frame.scale * w)), int(round(frame.ty))
        x0, y0 = max(0, x0), max(0, y0)
        crop = gray[y0:min(gray.shape[0], y1), x0:min(gray.shape[1], x1)]
        self.ok = crop.size > 0
        if not self.ok:
            return
        self.ink = cv2.adaptiveThreshold(crop, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 81, 15)
        self.dt_out = cv2.distanceTransform(cv2.bitwise_not(self.ink), cv2.DIST_L2, 3)
        self.dt_in = cv2.distanceTransform(self.ink, cv2.DIST_L2, 3)
        self.shape = crop.shape
        # the crop's origin, in page pixels relative to the plate's top-left corner
        self.ox, self.oy = x0 - frame.tx, y0 - (frame.ty - frame.sy * h)
        self.angles = np.linspace(0.0, 2.0 * np.pi, 360, endpoint=False)

    def samples(self, cx: float, cy: float, r: float):
        """Pixel coordinates (in the crop) of the circle's points that lie inside the plate."""
        f = self.frame
        px = (cx + r * np.cos(self.angles)) * f.scale - self.ox
        py = (self.h - (cy + r * np.sin(self.angles))) * f.sy - self.oy
        inside = (px >= 0) & (px < self.shape[1]) & (py >= 0) & (py < self.shape[0])
        return px[inside].astype(int), py[inside].astype(int)

    def cover(self, cx: float, cy: float, r: float, tol: float) -> float:
        xi, yi = self.samples(cx, cy, r)
        if xi.size < MIN_SAMPLES:
            return 0.0
        return float((self.dt_out[yi, xi] <= tol).mean()) * min(1.0, xi.size / FULL_SAMPLES)

    def stroke(self, cx: float, cy: float, r: float) -> float:
        """Mean half-width of the stroke the circle lies along."""
        xi, yi = self.samples(cx, cy, r)
        vals = [self.dt_in[max(0, y - 6):y + 7, max(0, x - 6):x + 7].max() for x, y in zip(xi[::6], yi[::6])]
        return float(np.mean(vals)) if vals else 0.0


def _search(sheet: _Sheet, r: float) -> tuple[float, float, float]:
    best = (0.0, 0.0, 0.0)
    for cx in np.arange(0.0, sheet.w + 1e-9, STEP_MM):
        for cy in np.arange(-r, sheet.h + r, STEP_MM):
            sc = sheet.cover(cx, cy, r, LOOSE_PX)
            if sc > best[0]:
                best = (sc, float(cx), float(cy))
    _s0, cx0, cy0 = best
    for cx in np.arange(cx0 - STEP_MM, cx0 + STEP_MM + 1e-9, 0.5):
        for cy in np.arange(cy0 - STEP_MM, cy0 + STEP_MM + 1e-9, 0.5):
            sc = sheet.cover(cx, cy, r, LOOSE_PX)
            if sc > best[0]:
                best = (sc, float(cx), float(cy))
    return best


def find_arc_cut(
    image: Path, frame: InkFrame, plate_mm: tuple[float, float], radii: list[float]
) -> tuple[float, tuple[float, float], dict] | None:
    """``(radius, (cx, cy), evidence)`` of the plate's cut-out arc, or ``None`` when the page does not say."""
    if cv2 is None or np is None:
        return None
    w, h = plate_mm
    cands = sorted({round(float(r), 3) for r in radii if MIN_R_FRAC * min(w, h) <= r <= 4.0 * max(w, h)})
    if not cands:
        return None
    sheet = _Sheet(image, frame, plate_mm)
    if not sheet.ok:
        return None
    fits = [(r, *_search(sheet, r)) for r in cands]
    fits = [f for f in fits if f[1] >= MIN_COVER]
    if not fits:
        return None
    # concentric arcs share ONE centre: fit it to all of them together, tight
    top = max(fits, key=lambda f: f[1])
    cx0, cy0 = top[2], top[3]
    near = [f for f in fits if (f[2] - cx0) ** 2 + (f[3] - cy0) ** 2 <= (0.03 * f[0]) ** 2]
    best_c = (-1.0, cx0, cy0)
    for cx in np.arange(cx0 - 8.0, cx0 + 8.0 + 1e-9, 0.5):
        for cy in np.arange(cy0 - 8.0, cy0 + 8.0 + 1e-9, 0.5):
            sc = sum(sheet.cover(cx, cy, f[0], TIGHT_PX) for f in near)
            if sc > best_c[0]:
                best_c = (sc, float(cx), float(cy))
    _s, cx, cy = best_c
    ranked = sorted(((sheet.stroke(cx, cy, f[0]), f[0]) for f in near), reverse=True)
    if len(ranked) > 1 and ranked[0][0] < WEIGHT_MARGIN * ranked[1][0]:
        return None          # two arcs of alike weight: which one cuts is not the page's to say
    radius = ranked[0][1]
    return radius, (cx, cy), {
        "cover": round(sheet.cover(cx, cy, radius, TIGHT_PX), 3),
        "stroke": [(round(s, 2), r) for s, r in ranked],
        "radii_tested": cands,
    }
