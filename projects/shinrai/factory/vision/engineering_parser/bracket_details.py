"""What the other views of a bracket show on its web and its flange, read from the ink.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A formed part is drawn as a flat plan view of the web, a face-on view of the flange and a
side view of the bend. The plan view alone builds the bracket's section; everything drawn ON a
leg -- a rounded free corner of the web, rounded corners of the flange, a hole through the
flange -- is in a view the section never reads. On a bracket sheet the web's free corners, the flange's corners and a hole in the flange were
all drawn in those views and none reached the model; the
bracket came out with none of them.

HOW. Orthographic views share a scale and are aligned, so ONE view's mapping (`ink_frame`) places
the others. The plan view is found like any plate; the flange's face-on view is the page's
``length x flange`` rectangle at the SAME scale and x, found by its four edges on the ink
(`find_strip_frame`). In each view the corners are judged by `corner_radii` against the radii the
sheet states, and the hole by laying rings of the stated diameters at the stated distances.

TRUST. Radii and diameters are chosen from numbers the sheet prints; a hole's position is one of
the printed distances (or the length/height minus one), never a measurement. Which edge of the
flange view is the bend and which the free edge is read from where the corners are rounded; with
no rounding to show it, the edge nearest the plan view is taken as the free edge and that is
recorded, because it is an assumption about how the views are arranged.
"""
from __future__ import annotations

import os

from engineering_parser.corner_radii import fit_corner_radii
from engineering_parser.ink_frame import (
    EDGE_TOL_PX, InkFrame, InkPage, _hole_fit, edge_supports, np, on_ink_share,
)


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: A ring counts as DRAWN when at least this share of it sits on ink.
RING_DRAWN = _num("FACTORY_BRACKET_RING_DRAWN", 0.85)
#: Pixels a ring is searched around its predicted centre.
SEARCH_PX = int(_num("FACTORY_BRACKET_SEARCH_PX", 3))
#: A row is a strip edge when ink runs across at least this share of the strip's width.
STRIP_EDGES_MIN = _num("FACTORY_BRACKET_STRIP_EDGES_MIN", 0.9)
#: At least one of the strip's two edge rows must run its WHOLE length, ends included.
STRIP_ENDS_MIN = _num("FACTORY_BRACKET_STRIP_ENDS_MIN", 0.9)
#: How far the strip's drawn height may differ from the plan's scale times the flange height.
STRIP_SLACK_LO = _num("FACTORY_BRACKET_STRIP_SLACK_LO", 0.85)
STRIP_SLACK_HI = _num("FACTORY_BRACKET_STRIP_SLACK_HI", 1.15)
#: A second strip candidate this close to the best makes the answer ambiguous: no strip.
STRIP_AMBIGUITY = _num("FACTORY_BRACKET_STRIP_AMBIGUITY", 0.03)


def find_strip_frame(
    page: InkPage, plan: InkFrame, length_mm: float, height_mm: float, plan_rows_px: tuple[float, float]
) -> InkFrame | None:
    """The mapping of the flange's face-on view: ``length x height`` mm, aligned with the plan.

    Views are aligned, so the strip has the plan's x mapping; only where it sits down the page,
    and how tall it is drawn, are unknown. Both come from the rows: a candidate edge is a row on
    which ink runs across (almost) the strip's whole width, and the strip is the PAIR of such rows,
    one flange height apart (within the drawing's own scale slack), with ink running up both ends
    between them. The plan view's own rows are skipped; two equally good pairs mean no answer.
    """
    if np is None or not page.ok:
        return None
    sx = plan.scale
    x0 = plan.tx
    x1 = plan.tx + sx * length_mm
    # a corner round shortens the ends of the free edge, so only the inner part of the run counts
    inner0, inner1 = int(x0 + 0.1 * (x1 - x0)), int(x1 - 0.1 * (x1 - x0))
    top, bottom = plan_rows_px
    rows = [
        y for y in range(2, page.height - 2)
        if not (top - 3 <= y <= bottom + 3)
        and (page.dt[y, inner0:inner1] <= 1.5).mean() >= STRIP_EDGES_MIN
    ]
    if not rows:
        return None
    # one line may be several pixels thick: keep each run's centre
    lines: list[float] = []
    start = prev = rows[0]
    for y in rows[1:] + [None]:
        if y is None or y - prev > 2:
            lines.append((start + prev) / 2.0)
            if y is not None:
                start = y
        if y is not None:
            prev = y
    nominal = sx * height_mm
    found: list[tuple[float, float, float]] = []
    for i, y_top in enumerate(lines):
        for y_bot in lines[i + 1:]:
            h_px = y_bot - y_top
            if not (STRIP_SLACK_LO * nominal <= h_px <= STRIP_SLACK_HI * nominal):
                continue
            sy = h_px / height_mm
            # The strip's ends may be mostly ARC (a corner radius near the flange height leaves
            # almost no straight end), so the ends are not asked to be drawn. What is asked: the
            # two edge rows, and that at least one of them runs the strip's WHOLE length -- the
            # edge whose corners are square.
            xs = np.linspace(x0, x1, 200)
            full = [on_ink_share(page.dt, xs, np.full_like(xs, y), EDGE_TOL_PX) for y in (y_top, y_bot)]
            if max(full) >= STRIP_ENDS_MIN:
                found.append((float(np.mean(full)), y_bot, sy))
    if not found:
        return None
    found.sort(reverse=True)
    score, y_bot, sy = found[0]
    if any(abs(f[1] - y_bot) > 6 and score - f[0] < STRIP_AMBIGUITY for f in found[1:]):
        return None
    # The strip's own ends, from the edge that runs its whole length: the plan's mapping is a few
    # pixels off at the far end, and a corner that is mostly arc has no straight end to measure from.
    y_full = max((y_bot - sy * height_mm, y_bot), key=lambda y: on_ink_share(page.dt, xs, np.full_like(xs, y), EDGE_TOL_PX))
    ends = _run_ends(page, y_full, int((x0 + x1) / 2))
    if ends is not None and abs(ends[0] - x0) < 0.02 * (x1 - x0) and abs(ends[1] - x1) < 0.02 * (x1 - x0):
        x0, sx = ends[0], (ends[1] - ends[0]) / length_mm
    edges = edge_supports(page, sx, x0, y_bot, length_mm, height_mm, sy=sy)
    return InkFrame(scale=sx, tx=x0, ty=y_bot, fit=0.0, source="strip", edges=edges,
                    scale_y=0.0 if abs(sy - sx) < 1e-9 else sy)


def _run_ends(page: InkPage, y: float, x_mid: int) -> tuple[float, float] | None:
    """Where the line through ``(x_mid, y)`` ends on the left and on the right, on stroke CORES."""
    from engineering_parser.ink_frame import core_dt

    dt = core_dt(page)
    if dt is None:
        dt = page.dt
    row = dt[int(round(y))]
    if row[x_mid] > 1.5:
        return None
    lo = hi = x_mid
    while lo > 0 and row[lo - 1] <= 1.5:
        lo -= 1
    while hi < len(row) - 1 and row[hi + 1] <= 1.5:
        hi += 1
    return float(lo), float(hi)


def _ring_fit(page: InkPage, frame: InkFrame, x_mm: float, y_mm: float, diameter_mm: float) -> float:
    cx, cy = frame.px(x_mm, y_mm)
    off = np.arange(-SEARCH_PX, SEARCH_PX + 1)
    gx, gy = np.meshgrid(off, off)
    return float(_hole_fit(page.dt, cx + gx, cy + gy, diameter_mm / 2.0 * frame.scale).max())


def fit_flange_hole(
    page: InkPage, frame: InkFrame, length_mm: float, height_mm: float,
    diameters: list[float], numbers: list[float],
) -> tuple[float, float, float] | None:
    """``(x mm, y mm, diameter mm)`` of the ONE hole drawn in the strip, or ``None``.

    The positions tried are the sheet's own printed numbers (and the length / height minus one),
    the diameters its own printed diameters; the hole is where a ring of one of them is drawn.
    Two different places fitting equally is no answer.
    """
    if np is None or not diameters or not numbers:
        return None
    xs = sorted({round(v, 3) for n in numbers for v in (n, length_mm - n) if 0 < v < length_mm})
    ys = sorted({round(v, 3) for n in numbers for v in (n, height_mm - n) if 0 < v < height_mm})
    hits: list[tuple[float, float, float, float]] = []
    for d in diameters:
        for x in xs:
            for y in ys:
                if d / 2.0 >= min(y, height_mm - y):
                    continue                                    # a hole that would break the edge
                fit = _ring_fit(page, frame, x, y, d)
                if fit >= RING_DRAWN:
                    hits.append((fit, x, y, d))
    if not hits:
        return None
    hits.sort(reverse=True)
    fit, x, y, d = hits[0]
    s = frame.scale
    # a near neighbour of the same hole fits too (within a ring's tolerance); a DIFFERENT place does not
    others = [h for h in hits[1:] if abs(h[1] - x) * s > 4 and abs(h[2] - y) * s > 4 and fit - h[0] < 0.05]
    return None if others else (x, y, d)


_END_OF = {"bottom_left": 0, "top_left": 0, "bottom_right": 1, "top_right": 1}   # which end of the length
_EDGE_OF = {"bottom_left": "bottom", "bottom_right": "bottom", "top_left": "top", "top_right": "top"}


def _one_edge(corners: dict[str, float]) -> str | None:
    """The edge all of these rounded corners are on, or ``None`` when there are none or they differ."""
    edges = {_EDGE_OF[c] for c in corners}
    return edges.pop() if len(edges) == 1 else None


def bracket_side_cuts(
    page_path, *, plan_mm: tuple[float, float], flange_mm: float, thickness_mm: float,
    radii: list[float], diameters: list[float], numbers: list[float], flange_along_x: bool = True,
) -> tuple[list[dict], dict]:
    """``(side cuts, record)`` for a bracket whose flange runs along the plan view's x edge.

    ``plan_mm`` is the plan view's ``(length, web)``: the bracket's length along the flange and the
    web's length out from the bend. The cuts are in the bracket's own frame (the web along x from the
    bend, the flange along y from the web, the length along z) as `ir.SideCut` documents. Nothing is
    returned unless the page shows the views that carry the evidence.
    """
    from engineering_parser.ink_frame import frame_for

    if not flange_along_x:
        # The flange runs along the plan's vertical edge. Turn the page a quarter clockwise so it runs
        # along a horizontal one: the plan's y (the flange's length) becomes the page's x, which keeps
        # z growing the same way, and every judgement below is the one already made.
        import tempfile
        from pathlib import Path

        import cv2

        img = cv2.imread(str(page_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return [], {}
        with tempfile.TemporaryDirectory() as tmp:
            turned = Path(tmp) / "turned.png"
            cv2.imwrite(str(turned), cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE))
            return bracket_side_cuts(
                turned, plan_mm=(plan_mm[1], plan_mm[0]), flange_mm=flange_mm, thickness_mm=thickness_mm,
                radii=radii, diameters=diameters, numbers=numbers, flange_along_x=True)

    length, web = plan_mm
    record: dict = {}
    if min(length, web, flange_mm, thickness_mm) <= 0:
        return [], record
    page, plan = frame_for(page_path, plan_mm)
    if plan is None or not page.ok:
        return [], {"skipped": "the plan view's outline is not found on the page"}
    cuts: list[dict] = []
    t = float(thickness_mm)

    # ---- the web: rounded corners of its free end, from the plan view
    web_corners = fit_corner_radii(page, plan, plan_mm, radii)
    free = _one_edge(web_corners)
    if web_corners and free is None:
        record["web_corners_ambiguous"] = sorted(web_corners)
    elif free is not None:
        for corner, r in sorted(web_corners.items()):
            z_end = _END_OF[corner]
            cuts.append({
                "kind": "corner_round", "plane": "xz", "offset": 0.0, "depth": t, "source": "ink",
                "center": [float(web), float(length) if z_end else 0.0],
                "radius": float(r), "inward": [-1, -1 if z_end else 1],
            })
        record["web_corners"] = {c: r for c, r in sorted(web_corners.items())}

    # ---- the flange: its face-on view sits at the plan's scale and x
    rows = (plan.ty - plan.sy * web, plan.ty)
    strip = find_strip_frame(page, plan, length, flange_mm, rows)
    if strip is None:
        record["flange_view"] = "not found"
        return cuts, record
    flange_corners = fit_corner_radii(page, strip, (length, flange_mm), radii, cap=1.0)
    free_edge = _one_edge(flange_corners)
    orientation = "ink"
    if free_edge is None:
        if flange_corners:
            record["flange_corners_ambiguous"] = sorted(flange_corners)
        # no rounding to show which edge is free: the edge nearest the plan view is taken to be it
        # (a top view sits beside the plan view on the side the flange rises toward)
        free_edge = "bottom" if strip.ty < plan.ty else "top"
        orientation = "assumed"
    record["flange_free_edge"] = {"edge": free_edge, "from": orientation}
    flange_ok = free_edge is not None and (not flange_corners or _one_edge(flange_corners) is not None)
    if flange_ok:
        for corner, r in sorted(flange_corners.items()):
            z_end = _END_OF[corner]
            cuts.append({
                "kind": "corner_round", "plane": "yz", "offset": 0.0, "depth": t, "source": "ink",
                "center": [float(flange_mm), float(length) if z_end else 0.0],
                "radius": float(r), "inward": [-1, -1 if z_end else 1],
            })
        if flange_corners:
            record["flange_corners"] = {c: r for c, r in sorted(flange_corners.items())}
        hole = fit_flange_hole(page, strip, length, flange_mm, diameters, numbers)
        if hole is not None:
            x, y, d = hole
            y_f = flange_mm - y if free_edge == "bottom" else y
            cuts.append({
                "kind": "hole", "plane": "yz", "offset": 0.0, "depth": t, "source": "ink",
                "center": [float(y_f), float(x)], "diameter": float(d),
            })
            record["flange_hole"] = {"diameter": d, "from_end": x, "from_bend": y_f}
    return cuts, record
