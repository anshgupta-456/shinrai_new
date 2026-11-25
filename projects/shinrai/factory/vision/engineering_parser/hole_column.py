"""Where across the plate does a column of holes sit? Read from its centre line.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A column of holes is drawn on a long dash-dot centre line running through every one of them, and
the circles themselves are symmetric about it, so the x at which ink runs along the column's whole
length is the column's x. That is a measurement (good to a pixel or so), not a reading: it is only
ever used to choose among numbers the sheet prints (`factory_pipeline._apply_hole_column`).
"""
from __future__ import annotations

from engineering_parser.ink_frame import InkFrame, InkPage, np


def column_x_from_ink(
    page: InkPage, frame: InkFrame, plate_mm: tuple[float, float], y_lo_mm: float, y_hi_mm: float,
    margin_mm: float = 2.5,
) -> float | None:
    """The x (mm from the plate's left edge) where ink runs along ``y_lo..y_hi``, or ``None``.

    Columns within ``margin_mm`` of either plate edge are skipped (the edges themselves are ink all
    the way down). The best column must be clearly the best: a plate crossed by several equally inked
    lines has no single centre line to find.
    """
    if np is None or not page.ok or y_hi_mm - y_lo_mm < 0.2 * plate_mm[1]:
        return None
    _, py_hi = frame.px(0.0, y_hi_mm)
    _, py_lo = frame.px(0.0, y_lo_mm)
    r0, r1 = int(round(min(py_hi, py_lo))), int(round(max(py_hi, py_lo)))
    c0 = int(round(frame.tx + margin_mm * frame.scale))
    c1 = int(round(frame.tx + (plate_mm[0] - margin_mm) * frame.scale))
    if r1 - r0 < 10 or c1 - c0 < 3 or r0 < 0 or r1 >= page.height or c0 < 0 or c1 >= page.width:
        return None
    # a dash-dot line is ink along 40-70 % of its length, a hole symbol adds to it at each hole
    ink = page.dt[r0:r1 + 1, c0:c1 + 1] <= 0.5
    share = ink.mean(axis=0)
    best = int(np.argmax(share))
    if share[best] < 0.30:
        return None
    # sub-pixel: the share-weighted centre of the peak's neighbourhood
    lo, hi = max(0, best - 2), min(len(share), best + 3)
    centre = float((np.arange(lo, hi) * share[lo:hi]).sum() / share[lo:hi].sum())
    others = np.delete(share, np.arange(max(0, best - 4), min(len(share), best + 5)))
    if len(others) and others.max() > 0.85 * share[best]:
        return None
    return (c0 + centre - frame.tx) / frame.scale
