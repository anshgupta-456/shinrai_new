"""Is this hole drawn round, or as a slot? Asked of the ink, hole by hole.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Nothing in the reader told a slot from a round hole unless the OCR happened to carry
the word `長穴` with a size. MEASURED 2026-10-21 on a customer sheet (a plate:
three M12 holes along the top, three slots along the bottom): Paddle read the slot callout
as a bare `3-12`, so all six came out as round Ø12 holes -- right positions, wrong shape for
half of them.

HOW. Every hole already has a position and a diameter (the chains and the printed callouts
own those). The page then answers one small question per hole: does the drawn symbol look
like a CIRCLE of that diameter, or an OBROUND of that width and some longer length? Each
hypothesis is an outline in millimetres, laid on the page at the hole's position, and scored
by how much of ITS OWN outline lands on ink (within a couple of pixels). Only the template's
outline is scored, so what else is nearby -- the centre-lines that cross every hole symbol,
leader lines, dimension text -- costs nothing, which is what defeated fitting the ring itself.

Measured on that sheet: the three top holes score 1.00 as circles (0.68-0.73 as any slot);
the three bottom holes score 1.00 as 17-long vertical obrounds (0.79-0.83 as circles).

TRUST. This owns SHAPE and LENGTH only. Position stays with the chain / callout that placed
the hole, and the width stays the hole's printed diameter. It converts a hole to a slot only
when the evidence is unambiguous: the best obround must clear ``SLOT_MIN`` and beat the circle
by ``MARGIN``. Anything weaker leaves the hole exactly as it was.

NO EVIDENCE IS NOT A SLOT. No OpenCV, an unreadable page, no usable plate outline or a
mapping that fits nothing returns ``{}``.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover — additive; callers degrade
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: Share of a template's outline that must land on ink for it to count as drawn.
SLOT_MIN = _num("FACTORY_SLOT_SYMBOL_MIN_SCORE", 0.85)
#: How far the obround must beat the circle. Measured 0.17-0.21 on real slots, and the
#: circle scores >= 0.99 on real round holes, so this sits well inside both.
MARGIN = _num("FACTORY_SLOT_SYMBOL_MARGIN", 0.12)
#: Pixels an outline point may sit from ink and still count as on it.
TOL_PX = _num("FACTORY_SLOT_SYMBOL_TOL_PX", 2.5)
#: A slot is at least this much longer than wide (mm) and at most this many times.
MIN_EXTRA_MM = 1.0
MAX_LENGTH_FACTOR = 3.0
#: Holes smaller than this cannot be told from the ink at page resolution.
MIN_DIAMETER_MM = _num("FACTORY_SLOT_SYMBOL_MIN_DIA_MM", 3.0)
#: Past this many holes the lane stands down: a perforated sheet is not a slot question.
MAX_HOLES = int(_num("FACTORY_SLOT_SYMBOL_MAX_HOLES", 48))
#: Centre search, in pixels: the page-to-mm mapping drifts a few pixels across a long plate.
SEARCH_X_PX = int(_num("FACTORY_SLOT_SYMBOL_SEARCH_X_PX", 18))
SEARCH_Y_PX = int(_num("FACTORY_SLOT_SYMBOL_SEARCH_Y_PX", 10))
SEARCH_STEP_PX = 2
#: Template resolution (points on the outline).
OUTLINE_POINTS = 240


@dataclass(frozen=True)
class SlotFit:
    """What the ink says one hole's symbol is."""

    is_slot: bool
    length_mm: float          # overall length along the long axis (== width when round)
    angle_deg: float          # long axis, degrees from +X (0 or 90)
    slot_score: float
    circle_score: float


def _outline(width: float, length: float, angle_deg: float):
    """Points (mm, relative to centre, y up) on an obround; a circle when length <= width."""
    r = width / 2.0
    off = max((length - width) / 2.0, 0.0)
    per = 2.0 * math.pi * r + 4.0 * off
    pts = []
    for i in range(OUTLINE_POINTS):
        t = per * i / OUTLINE_POINTS
        if t < math.pi * r:
            a = t / r - math.pi / 2.0
            p = (off + r * math.cos(a), r * math.sin(a))
        elif t < math.pi * r + 2.0 * off:
            p = (off - (t - math.pi * r), r)
        elif t < 2.0 * math.pi * r + 2.0 * off:
            a = (t - math.pi * r - 2.0 * off) / r + math.pi / 2.0
            p = (-off + r * math.cos(a), r * math.sin(a))
        else:
            p = (-off + (t - 2.0 * math.pi * r - 2.0 * off), -r)
        pts.append(p)
    arr = np.asarray(pts, dtype=np.float64)
    c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    return np.stack([arr[:, 0] * c - arr[:, 1] * s, arr[:, 0] * s + arr[:, 1] * c], axis=1)


def _best_score(dt, cx: float, cy: float, pts_mm, sx: float, sy: float) -> tuple[float, float]:
    """``(hard, soft)`` at the best centre offset of a small grid.

    ``hard`` is the share of the outline within ``TOL_PX`` of ink -- what the decision uses.
    ``soft`` is the mean closeness (1 at the ink, 0 at ``TOL_PX``) -- used only to choose
    between templates that tie on ``hard``, as neighbouring lengths do within half a mm.
    The offset is chosen on ``soft`` so the two describe the same placement."""
    h, w = dt.shape
    ox = np.arange(-SEARCH_X_PX, SEARCH_X_PX + 1, SEARCH_STEP_PX)
    oy = np.arange(-SEARCH_Y_PX, SEARCH_Y_PX + 1, SEARCH_STEP_PX)
    gx, gy = np.meshgrid(ox, oy)                                    # (ny, nx)
    px = (cx + pts_mm[:, 0] * sx)[None, None, :] + gx[:, :, None]   # (ny, nx, n)
    py = (cy - pts_mm[:, 1] * sy)[None, None, :] + gy[:, :, None]
    xi = np.clip(np.rint(px).astype(np.int64), 0, w - 1)
    yi = np.clip(np.rint(py).astype(np.int64), 0, h - 1)
    inside = (px >= 0) & (px <= w - 1) & (py >= 0) & (py <= h - 1)
    d = np.where(inside, dt[yi, xi], np.inf)
    soft = np.clip(1.0 - d / TOL_PX, 0.0, 1.0).mean(axis=2)
    hard = (d <= TOL_PX).mean(axis=2)
    k = np.unravel_index(int(np.argmax(soft)), soft.shape)
    return float(hard[k]), float(soft[k])


def _candidate_lengths(width: float) -> list[float]:
    ls = [width + k for k in (1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25)]
    return [l for l in ls if l <= width * MAX_LENGTH_FACTOR + 12.0]


def fit_hole_symbols(
    page: Path,
    *,
    plate_bbox_px: tuple[float, float, float, float],
    plate_mm: tuple[float, float],
    holes: list[tuple[str, float, float, float]],
) -> dict[str, SlotFit]:
    """``{hole id: SlotFit}`` for the holes the ink could judge.

    ``plate_bbox_px`` is the plate's outline on the page, ``plate_mm`` its (width, height),
    ``holes`` are ``(id, centre x mm, centre y mm, diameter mm)`` in the plate's own frame,
    origin bottom-left, y up. Holes the ink cannot judge are simply absent.
    """
    if cv2 is None or np is None or not holes or len(holes) > MAX_HOLES:
        return {}
    w_mm, h_mm = plate_mm
    px0, py0, px1, py1 = plate_bbox_px
    if w_mm <= 0 or h_mm <= 0 or px1 - px0 <= 0 or py1 - py0 <= 0:
        return {}
    sx, sy = (px1 - px0) / w_mm, (py1 - py0) / h_mm
    # The page must be drawn to ONE scale. A plate whose pixel aspect disagrees with its
    # millimetre aspect has been mis-framed, and every position would be wrong.
    if abs(sx - sy) / max(sx, sy) > 0.10:
        return {}
    try:
        gray = cv2.imread(str(page), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return {}
        _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        dt = cv2.distanceTransform(cv2.bitwise_not(ink), cv2.DIST_L2, 3)
    except Exception:  # noqa: BLE001 — a page we cannot read judges nothing
        return {}

    out: dict[str, SlotFit] = {}
    for hid, hx, hy, dia in holes:
        if dia < MIN_DIAMETER_MM:
            continue
        cx, cy = px0 + hx * sx, py0 + (h_mm - hy) * sy
        circle, _ = _best_score(dt, cx, cy, _outline(dia, dia, 0.0), sx, sy)
        best = (0.0, 0.0, dia, 0.0)          # (soft, hard, length, angle)
        for length in _candidate_lengths(dia):
            for angle in (0.0, 90.0):
                hard, soft = _best_score(dt, cx, cy, _outline(dia, length, angle), sx, sy)
                if (soft, hard) > best[:2]:
                    best = (soft, hard, length, angle)
        # Refine the length around the coarse winner, half a millimetre at a time.
        if best[1] > 0:
            for length in (best[2] - 1.0, best[2] - 0.5, best[2] + 0.5, best[2] + 1.0):
                if length <= dia + MIN_EXTRA_MM / 2.0:
                    continue
                hard, soft = _best_score(dt, cx, cy, _outline(dia, length, best[3]), sx, sy)
                if (soft, hard) > best[:2]:
                    best = (soft, hard, length, best[3])
        _, slot_score, length, angle = best
        is_slot = slot_score >= SLOT_MIN and slot_score - circle >= MARGIN
        if not is_slot and circle < SLOT_MIN:
            continue                      # neither fits: the ink says nothing about this hole
        out[hid] = SlotFit(
            is_slot=is_slot,
            length_mm=round(length, 2) if is_slot else dia,
            angle_deg=angle if is_slot else 0.0,
            slot_score=round(slot_score, 3),
            circle_score=round(circle, 3),
        )
    return out
