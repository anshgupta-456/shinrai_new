"""A bar's holes read from its face view: crop it at full resolution, then stitch what each reader is good at.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. MEASURED 2026-11-26 on KS-452 page 2, whose Z bar has 16 Ø13 holes in two staggered rows along its
face view. Shown the WHOLE page (shrunk to 1600 px, as every look sends it) the model counted 12 and named
the wrong face; shown ONLY the face view at the page's own resolution it read both printed chains exactly
(17 numbers along, 20/49/56/70 across) on every run and counted 16 -- but enlarging the crop 2x brought the
count back to 14. The model keeps every pixel it is sent (about one token per 32 x 32 px), so the loss is
the shrinking, and a count is the model's weakest answer at any size.

WHAT. Each reader does only what it does reliably, and the answers are stitched in page pixels:
  * PIXELS find the face view (the long box whose two long sides and two short ends are drawn lines),
    find every hole mark in it (small round marks of one size, not dashes, not specks) and group them into
    columns along the bar and rows across it -- counting is geometry, not reading.
  * THE MODEL reads, on a crop of just that box at full resolution, the numbers printed along it and
    across it -- reading printed digits is what it does well.
  * The stitch: the chain along gives one position per COLUMN (so the columns the pixels found must be
    exactly the count the chain needs), the chain across gives the heights the rows sit at (the rows, in
    order, take the nearest heights the chain prints), and the kernel drills each row through the leg of
    the section at that height (`factory_kernel.bend_build`). Any disagreement places nothing.

TRUST. Pixel positions are only used for ORDER and grouping -- a hand-drawn face view is not to scale
(KS-452: 0.54 px/mm along, 0.85 px/mm across). Every millimetre comes from a printed number.
"""
from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

try:  # pragma: no cover -- the image libraries are optional in some environments
    import cv2
    import numpy as np
except Exception:  # noqa: BLE001
    cv2 = None
    np = None

#: A pixel darker than this is ink (fax and scanned sheets are near black-and-white).
INK_LEVEL = 160
#: A long side of the face view spans at least this share of the page width.
MIN_SIDE_FRAC = 0.30
#: The face view's height, as a share of the page height.
MIN_HEIGHT_FRAC, MAX_HEIGHT_FRAC = 0.02, 0.30
#: A short end must cover this share of the box's height. MEASURED on KS-452 page 2: the dimension line
#: above the Z's face view pairs with the box's bottom side, and the box's own ends cover 0.86 of that.
END_COVER = 0.90
#: A hole mark: at most this share of the box's height, never more elongated than this. MEASURED on the
#: same view: rings 10-17 px and at most 1.6:1, the dashes of its bend line 3-5 px tall and 2:1 or longer.
MARK_MAX_FRAC, MARK_MAX_ASPECT = 0.20, 1.8
#: ... and at least this share of it: the same view's fax specks are 4-5 px (3 %), its rings 10-17 px (6 %+).
MARK_MIN_FRAC = 0.04
#: Dashes this close together are one dashed line (closed before long lines are removed).
DASH_GAP_PX = 25
#: The marks of a face view spread along it (holes along a bar), not bunched at one end like a legend.
MARKS_SPREAD = 0.5
#: A face view is empty paper around its marks: other solid blobs at most this share of the marks.
#: MEASURED on KS-452 page 2: the Z view 3 per 16 marks, the page's text table 144 per 155.
CLUTTER_MAX = 0.5
#: How far a row may sit from the height the chain prints for it, as a share of the box's height
#: (the view is not to scale, so this is loose; ORDER is the real guard).
ROW_MATCH_FRAC = 0.20
#: How far a printed total may differ from the number it must equal.
MATCH_MM = 0.6


@dataclass
class FaceView:
    """The face view's box in page pixels and the long lines drawn inside it."""

    x0: int
    y0: int
    x1: int
    y1: int
    inner_lines: list[int] = field(default_factory=list)

    @property
    def height(self) -> int:
        return self.y1 - self.y0

    @property
    def width(self) -> int:
        return self.x1 - self.x0


def _gray(png: Path):
    if cv2 is None or np is None:
        return None
    return cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)


def _segments(mask, axis: int) -> list[tuple[int, int, int]]:
    """Each drawn line of ``mask`` as ``(position, start, end)``: rows (axis 0) or columns (axis 1)."""
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask.astype("uint8"), connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, _area = stats[i]
        if axis == 0:
            out.append((int(round(centroids[i][1])), int(x), int(x + w)))
        else:
            out.append((int(round(centroids[i][0])), int(y), int(y + h)))
    return out


def _long_lines(ink, *, horizontal: bool, min_len: int):
    """Long straight lines of ``ink``, tolerating the slant of a hand-ruled or faxed line."""
    if horizontal:
        thick = cv2.dilate(ink, np.ones((5, 1), "uint8"))
        return cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, max(3, min_len)), "uint8"))
    thick = cv2.dilate(ink, np.ones((1, 5), "uint8"))
    return cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((max(3, min_len), 1), "uint8"))


def find_face_views(gray) -> list[FaceView]:
    """Every box on the page drawn as two long horizontal sides joined by two short drawn ends.

    Boxes inside another box with the same ends are not separate views: they become the outer box's
    ``inner_lines`` (KS-452's Z face view is split by its bend line).
    """
    if gray is None:
        return []
    h_page, w_page = gray.shape[:2]
    ink = (gray < INK_LEVEL).astype("uint8")
    horiz = _segments(_long_lines(ink, horizontal=True, min_len=int(MIN_SIDE_FRAC * w_page * 0.6)), 0)
    horiz = [s for s in horiz if s[2] - s[1] >= MIN_SIDE_FRAC * w_page]
    vert = _segments(_long_lines(ink, horizontal=False, min_len=max(12, int(MIN_HEIGHT_FRAC * h_page * 0.8))), 1)
    boxes: list[FaceView] = []
    horiz.sort()
    for i, (ya, ax0, ax1) in enumerate(horiz):
        for yb, bx0, bx1 in horiz[i + 1:]:
            gap = yb - ya
            if gap < MIN_HEIGHT_FRAC * h_page or gap > MAX_HEIGHT_FRAC * h_page:
                continue
            lo, hi = max(ax0, bx0), min(ax1, bx1)
            if hi - lo < MIN_SIDE_FRAC * w_page:
                continue
            ends = [x for x, v0, v1 in vert
                    if lo - 0.03 * w_page <= x <= hi + 0.03 * w_page
                    and min(v1, yb) - max(v0, ya) >= END_COVER * gap]
            if len(ends) < 2:
                continue
            # The ends are the lines where the long sides END -- not a dimension line drawn just outside
            # (KS-452: the across chain's line stands 46 px beyond the Z face view's right end).
            left, right = min(ends, key=lambda x: abs(x - lo)), min(ends, key=lambda x: abs(x - hi))
            if right - left < MIN_SIDE_FRAC * w_page:
                continue
            boxes.append(FaceView(left, ya, right, yb))
    # Nested boxes sharing their ends are one view split by an inner line.
    outer: list[FaceView] = []
    for b in sorted(boxes, key=lambda b: -(b.height * b.width)):
        tol = 0.02 * w_page
        host = next((o for o in outer if abs(o.x0 - b.x0) <= tol and abs(o.x1 - b.x1) <= tol
                     and o.y0 <= b.y0 and b.y1 <= o.y1), None)
        if host is None:
            outer.append(b)
            continue
        for y in (b.y0, b.y1):
            if host.y0 < y < host.y1 and all(abs(y - v) > 3 for v in host.inner_lines):
                host.inner_lines.append(y)
    for o in outer:
        o.inner_lines.sort()
    return outer


def hole_marks(gray, face: FaceView) -> list[tuple[float, float]]:
    """``[(x, y)]`` page-pixel centres of the hole marks inside ``face``, left to right.

    A mark is a small compact blob of ink (a drawn ring or dot) that is not part of a long line, between
    ``MARK_MIN_FRAC`` (a speck of fax noise is smaller) and ``MARK_MAX_FRAC`` of the box's height, never
    more elongated than ``MARK_MAX_ASPECT`` (a dash is).
    """
    return [(x, y) for x, y, _s in _mark_blobs(gray, face)[0]]


def _mark_blobs(gray, face: FaceView) -> tuple[list[tuple[float, float, float]], int]:
    """``([(x, y, size)], others)``: the hole marks with their blob sizes, and how many OTHER blobs of ink
    (4 px or more, not part of a line) the box holds -- glyphs, if it is a table."""
    if gray is None or cv2 is None:
        return [], 0
    pad = 3
    x0, y0, x1, y1 = face.x0 + pad, face.y0 + pad, face.x1 - pad, face.y1 - pad
    if x1 <= x0 or y1 <= y0:
        return [], 0
    sub = (gray[y0:y1, x0:x1] < INK_LEVEL).astype("uint8")
    # Long lines go first -- the drawn ones and the dashed ones (a bend line), which become long once the
    # gaps between their dashes are closed. Holes in a row are much further apart than that.
    dashed = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((1, DASH_GAP_PX), "uint8"))
    lines = _long_lines(dashed, horizontal=True, min_len=max(20, int(0.2 * sub.shape[1])))
    lines |= _long_lines(sub, horizontal=False, min_len=max(12, int(0.6 * sub.shape[0])))
    lines = cv2.dilate(lines, np.ones((3, 3), "uint8"))
    sub = sub & (1 - lines)
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(sub, connectivity=8)
    cand, solid = [], 0
    for i in range(1, n):
        _x, _y, w, h, _area = stats[i]
        size, small = max(w, h), max(1, min(w, h))
        if size < 4:
            continue
        # Clutter is counted only for blobs with a body: a glyph's stroke is 3 px or more, while what a
        # slanted dashed line leaves behind is 1-2 px slivers (MEASURED on KS-452's Z view: 18 such bits).
        is_solid = size >= 5 and small >= 3
        solid += is_solid
        if (size > MARK_MAX_FRAC * face.height or size < MARK_MIN_FRAC * face.height
                or size / small > MARK_MAX_ASPECT):
            continue
        cand.append((float(size), float(centroids[i][0]) + x0, float(centroids[i][1]) + y0, is_solid))
    marks = sorted((x, y, size) for size, x, y, _s in cand)
    return marks, solid - sum(1 for c in cand if c[3])


def _mark_size(gray, face: FaceView, marks: list[tuple[float, float]] | None = None) -> float:
    """The typical mark size in ``face`` (the median blob size of its marks), for grouping and spacing."""
    sizes = sorted(s for _x, _y, s in _mark_blobs(gray, face)[0])
    return float(sizes[len(sizes) // 2]) if sizes else 0.0


def choose_face_view(gray) -> tuple[FaceView, list[tuple[float, float]]] | None:
    """The page's face view and its marks: the box of empty paper whose marks spread along it.

    A title block, a table or a form header is also a long box, but its small marks are glyphs among many
    other glyphs (``CLUTTER_MAX``), or bunched in one place (``MARKS_SPREAD``). Of the boxes that pass,
    the one with the most marks; ``None`` when no box passes.
    """
    best = None
    for face in find_face_views(gray):
        blobs, others = _mark_blobs(gray, face)
        marks = [(x, y) for x, y, _s in blobs]
        if len(marks) < 2 or others > CLUTTER_MAX * len(marks):
            continue                              # a box cluttered with other ink is text, not a view
        xs = [x for x, _ in marks]
        if max(xs) - min(xs) < MARKS_SPREAD * face.width:
            continue
        if best is None or len(marks) > len(best[1]):
            best = (face, marks)
    return best


def _groups(values: list[float], gap: float) -> list[list[int]]:
    """Indices of ``values`` grouped where neighbours (in sorted order) are closer than ``gap``."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out: list[list[int]] = []
    for i in order:
        if out and values[i] - values[out[-1][-1]] <= gap:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def side_slope(gray, face: FaceView) -> float:
    """How much the face view's long sides fall per pixel across (a faxed or scanned page is skewed).

    The mean ink row of a thin band around each long side, column by column, fitted with a line; the two
    sides averaged. 0.0 when nothing can be fitted.
    """
    if gray is None or np is None:
        return 0.0
    slopes = []
    for y in (face.y0, face.y1):
        band = gray[max(0, y - 6):y + 7, face.x0 + 10:face.x1 - 10] < INK_LEVEL
        cols = np.nonzero(band.any(axis=0))[0]
        if cols.size < 0.5 * band.shape[1]:
            continue
        ys = np.array([np.nonzero(band[:, c])[0].mean() for c in cols])
        slopes.append(float(np.polyfit(cols.astype(float), ys, 1)[0]))
    return sum(slopes) / len(slopes) if slopes else 0.0


def _match_rows(fracs: list[float], bounds: list[float]) -> list[int] | None:
    """Each row (top to bottom, as a share of the view's height) matched to one printed height, in order.

    The assignment keeps the order (a row above another takes a height above the other's) and minimises the
    total distance; a row further than ``ROW_MATCH_FRAC`` from its height means the reading does not fit.
    """
    k, m = len(fracs), len(bounds)
    if k == 0 or k > m:
        return None
    memo: dict[tuple[int, int], tuple[float, list[int]] | None] = {}

    def go(i: int, j: int) -> tuple[float, list[int]] | None:
        if i == k:
            return 0.0, []
        if (i, j) in memo:
            return memo[(i, j)]
        out = None
        for jj in range(j, m - (k - i) + 1):
            dist = abs(fracs[i] - bounds[jj])
            if dist > ROW_MATCH_FRAC:
                continue
            rest = go(i + 1, jj + 1)
            if rest is not None and (out is None or dist + rest[0] < out[0]):
                out = (dist + rest[0], [jj] + rest[1])
        memo[(i, j)] = out
        return out

    got = go(0, 0)
    return got[1] if got else None


def stitch(
    face: FaceView, marks: list[tuple[float, float]], numbers: dict | None, facts: dict, *,
    diameter: float | None, mark_size: float, slope: float = 0.0,
) -> dict | str:
    """The holes the face view shows, as rows the kernel drills -- or why they cannot be placed.

    ``numbers`` is the crop's reading: ``along`` (the chain along the bar, end to end) and ``across``
    (the chain across it, top to bottom), plus the model's own ``count`` (recorded, never trusted).
    The marks are grouped into columns (along) and rows (across) by their pixel positions, deskewed by
    ``slope``. The along chain must place exactly one position per column (`bend_look._hole_positions`,
    which also expands a margin + pitch pattern); the across chain must add up to the section's height
    (a SIDE view: the face view sees the vertical legs) and its heights take the rows in order.
    """
    import bend_look as BL

    if not marks:
        return "no hole marks in the face view"
    if not diameter or diameter <= 0:
        return "no hole size printed"
    if not isinstance(numbers, dict):
        return "the face view's numbers could not be read"
    along = [float(v) for v in numbers.get("along") or [] if BL._positive(v) is not None]
    across = [float(v) for v in numbers.get("across") or [] if BL._positive(v) is not None]
    length = float(facts.get("length") or 0)
    gap = max(mark_size, 4.0)
    # columns along the bar, rows across it -- by pixel position only
    cols = _groups([x for x, _ in marks], gap)
    ys = [y - slope * (x - face.x0) for x, y in marks]
    rows = _groups(ys, gap)
    positions = BL._hole_positions(along, len(cols), length)
    if positions is None:
        return (f"{len(cols)} column(s) of holes drawn, but the chain along the bar ({len(along)} numbers, "
                f"total {sum(along):g}) does not place that many on a {length:g} mm bar")
    z_of_col, chain_from = positions
    ext = BL._section_extents(facts, [float(v) for v in facts.get("legs") or []])
    if ext is None:
        return "the section has no extent"
    height = ext[1]
    if not across or abs(sum(across) - height) > MATCH_MM:
        return (f"the chain across the face view adds up to {sum(across):g}, not the section's height "
                f"{height:g} (only a side view is placed)")
    bounds, at = [], 0.0
    for v in across[:-1]:
        at += v
        bounds.append(round(at, 3))
    row_y = [sum(ys[i] for i in r) / len(r) for r in rows]
    fracs = [(y - face.y0) / max(1, face.height) for y in row_y]
    picked = _match_rows(fracs, [b / height for b in bounds])
    if picked is None:
        return f"{len(rows)} row(s) of holes drawn, and the chain across {across} has no heights for them in order"
    col_of = {i: ci for ci, c in enumerate(cols) for i in c}
    out_rows = []
    for r, j in zip(rows, picked):
        out_rows.append({"from_top": bounds[j], "z": sorted(z_of_col[col_of[i]] for i in r)})
    # Two holes closer than a diameter would overlap: the reading cannot be right.
    pts = [(z, row["from_top"]) for row in out_rows for z in row["z"]]
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if ((pts[i][0] - pts[j][0]) ** 2 + (pts[i][1] - pts[j][1]) ** 2) ** 0.5 < diameter:
                return "two placed holes would overlap"
    model_count = numbers.get("count")
    return {"rows": out_rows, "diameter": float(diameter), "count": len(marks), "chain_from": chain_from,
            "model_count": model_count if isinstance(model_count, int) else None, "from": "face_view_pixels"}


_NUMBERS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["along", "across", "count"],
    "properties": {
        "along": {"type": "array", "maxItems": 40, "items": {"type": "number"}},
        "across": {"type": "array", "maxItems": 10, "items": {"type": "number"}},
        "count": {"type": ["integer", "null"]},
    },
}
_NUMBERS_PROMPT = (
    "This is a crop of an engineering drawing: a long thin rectangle (the face view of a bent bar) with small "
    "circles (holes) inside it, and dimension numbers printed around it. Read only PRINTED numbers.\n"
    "along: every number of the dimension chain printed along the rectangle's long side, from left to right. "
    "A ditto mark ('' or 〃) repeats the number before it: write the number again for every mark.\n"
    "across: the numbers printed one above the other beside one SHORT end of the rectangle, from top to bottom.\n"
    "count: how many small circles are drawn inside the rectangle."
)
#: The crop around the box, as shares of its height (above, below) and width (each side): the chain along
#: is printed above it, the chain across beside one end.
CROP_ABOVE, CROP_BELOW, CROP_SIDE = 0.8, 0.3, 0.08
#: A crop is sent at the page's own resolution, never enlarged (MEASURED: 2x lost two holes of 16).
CROP_MAX_SIDE = 2400


def crop_b64(png: Path, face: FaceView) -> str | None:
    """The face view and the numbers printed around it, at the page's own resolution, as base64 PNG."""
    try:
        from PIL import Image

        with Image.open(png) as im:
            im = im.convert("L")
            w, h = im.size
            box = (max(0, int(face.x0 - CROP_SIDE * face.width)), max(0, int(face.y0 - CROP_ABOVE * face.height)),
                   min(w, int(face.x1 + CROP_SIDE * face.width)), min(h, int(face.y1 + CROP_BELOW * face.height)))
            im = im.crop(box)
            if max(im.size) > CROP_MAX_SIDE:
                im.thumbnail((CROP_MAX_SIDE, CROP_MAX_SIDE), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def face_view_enabled() -> bool:
    """On by default; ``FACTORY_FACE_VIEW_STITCH=0`` never reads a face view this way."""
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_FACE_VIEW_STITCH", default=True)


async def holes_from_face_view(png: Path, facts: dict, *, diameter: float | None) -> dict | str:
    """The bar's holes read from its face view (pixels + a cropped reading, stitched), or why not."""
    import bend_look as BL

    gray = _gray(png)
    got = choose_face_view(gray)
    if got is None:
        return "no face view with hole marks found on the page"
    face, marks = got
    img = crop_b64(png, face)
    if img is None:
        return "the face view could not be cropped"
    numbers = await BL._ask_json(png, _NUMBERS_PROMPT, _NUMBERS_SCHEMA, "face_numbers", 600, image_b64=img)
    return stitch(face, marks, numbers, facts, diameter=diameter, mark_size=_mark_size(gray, face, marks),
                  slope=side_slope(gray, face))
