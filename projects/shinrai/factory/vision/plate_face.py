"""A flat plate's size and holes read from its drawn view: pixels find the holes, the model reads the chains around it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. MEASURED 2026-11-26 on KS-452 page 1, two hand-drawn plates whose sizes are written only as dimension chains
(`25 | 258 | 25` above, `74 | 80 | 80 | 74` below, `145 | 25` and `16 | 80 | 74` beside) -- no overall number at
all. The model returned 290 x 145 for the first plate (neither is a total of anything printed) and no holes; the
second plate came back with one Ø25 hole (the `25` of a chain) instead of its twelve Ø13. The OCR reads none of the
handwriting, and the sketch is not to scale (0.91 px/mm across, 1.09 down), so no step that measures the ink in
millimetres can place a hole.

WHAT. The same division of labour as a bar's face view (`bar_face`):
  * PIXELS find the plate's outline (a box drawn by two horizontal and two vertical lines) and every hole mark
    inside it -- counting and grouping is geometry.
  * THE MODEL reads, on a crop of the plate and the white around it at the page's own resolution, the four chains
    printed along its sides -- reading printed digits is what it does well.
  * The stitch: every chain along a side must add up to the same total (that is the plate's size); the points
    where a chain's numbers meet are the places a hole can sit on that axis; each drawn mark takes the place
    nearest it on each axis, by its position as a SHARE of the drawn outline (the outline is not to scale, so a
    share is the only thing a pixel says). A mark with no place near it, a mark between two places, or two marks
    on one place, and nothing is placed.

TRUST. Every millimetre comes from a printed number; pixels give only which number each mark stands on.
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

from bar_face import INK_LEVEL, _gray, _long_lines, _segments, cv2, np

#: A plate's outline: its sides are at least this share of the crop's width and height.
MIN_SIDE_FRAC = 0.12
#: An end must cover this share of the gap between the two horizontal sides (a dimension line beside the plate
#: does not join its top and bottom).
END_COVER = 0.85
#: A hole mark, as a share of the outline's SHORTER side, and never more elongated than this.
MARK_MIN_FRAC, MARK_MAX_FRAC, MARK_MAX_ASPECT = 0.025, 0.15, 1.8
#: Marks of one plate are drawn one size: a blob under this share of the median mark is a speck.
MARK_SPECK_FRAC = 0.5
#: Other blobs of ink inside the outline, at most this share of the marks (more is text: a table, a form).
CLUTTER_MAX = 0.5
#: How far a mark may sit from the place it takes, as a share of the outline's side (the sketch is not to scale).
PLACE_FRAC = 0.12
#: ... and the place it takes must be clearly the nearest: at most this share of the distance to the next one.
PLACE_CLEAR = 0.8
#: How far two chains along one side may disagree about its total.
MATCH_MM = 0.6


@dataclass
class Box:
    """The plate's outline in page pixels."""

    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self) -> int:
        return self.x1 - self.x0

    @property
    def height(self) -> int:
        return self.y1 - self.y0


def find_boxes(gray) -> list[Box]:
    """Every rectangle drawn by two horizontal lines joined at both ends by vertical lines."""
    if gray is None or cv2 is None:
        return []
    h_page, w_page = gray.shape[:2]
    ink = (gray < INK_LEVEL).astype("uint8")
    min_w, min_h = int(MIN_SIDE_FRAC * w_page), int(MIN_SIDE_FRAC * h_page)
    # A hand-ruled side drifts (KS-452's 308 plate: its right side moves 15 px over 290), so the straight-line
    # filter keeps only short straight runs of it; asked for runs as long as the side, it kept none and the plate
    # had no outline. Short runs that touch are still one line (`_segments` joins what is connected).
    piece = max(12, int(0.25 * min(min_w, min_h)))
    horiz = sorted(s for s in _segments(_long_lines(ink, horizontal=True, min_len=piece), 0) if s[2] - s[1] >= min_w)
    vert = [s for s in _segments(_long_lines(ink, horizontal=False, min_len=piece), 1) if s[2] - s[1] >= min_h * 0.8]
    out: list[Box] = []
    for i, (ya, ax0, ax1) in enumerate(horiz):
        for yb, bx0, bx1 in horiz[i + 1:]:
            gap = yb - ya
            if gap < min_h:
                continue
            lo, hi = max(ax0, bx0), min(ax1, bx1)
            if hi - lo < min_w:
                continue
            ends = [x for x, v0, v1 in vert
                    if lo - 0.03 * w_page <= x <= hi + 0.03 * w_page and min(v1, yb) - max(v0, ya) >= END_COVER * gap]
            if len(ends) < 2:
                continue
            left, right = min(ends, key=lambda x: abs(x - lo)), min(ends, key=lambda x: abs(x - hi))
            if right - left >= min_w:
                out.append(Box(left, ya, right, yb))
    return out


def mark_blobs(gray, box: Box) -> tuple[list[tuple[float, float, float]], int]:
    """``([(x, y, size)], others)``: the hole marks inside ``box`` and how many other solid blobs it holds."""
    if gray is None or cv2 is None:
        return [], 0
    # Only STRAIGHT lines are removed -- no gap-closing first: closed, a leftover piece of a slanted side 17 px
    # above a hole became one "line" with it and the hole was removed (KS-452: its 7th hole was lost that way).
    gx0, gy0 = max(0, box.x0), max(0, box.y0)
    sub = (gray[gy0:box.y1, gx0:box.x1] < INK_LEVEL).astype("uint8")
    if sub.size == 0:
        return [], 0
    short = min(box.width, box.height)
    lines = _long_lines(sub, horizontal=True, min_len=max(20, int(0.2 * box.width)))
    lines |= _long_lines(sub, horizontal=False, min_len=max(20, int(0.2 * box.height)))
    sub = sub & (1 - cv2.dilate(lines, np.ones((5, 5), "uint8")))
    inset = 6
    x0, y0 = gx0, gy0
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(sub, connectivity=8)
    cand, solid = [], 0
    for i in range(1, n):
        _x, _y, w, h, _area = stats[i]
        size, small = max(w, h), max(1, min(w, h))
        cx, cy = float(centroids[i][0]) + x0, float(centroids[i][1]) + y0
        if size < 4 or not (box.x0 + inset < cx < box.x1 - inset and box.y0 + inset < cy < box.y1 - inset):
            continue                                  # a speck, or ink outside the outline
        is_solid = size >= 5 and small >= 3
        solid += is_solid
        if size > MARK_MAX_FRAC * short or size < MARK_MIN_FRAC * short or size / small > MARK_MAX_ASPECT:
            continue
        cand.append((cx, cy, float(size), is_solid))
    if cand:
        median = sorted(c[2] for c in cand)[len(cand) // 2]
        kept = [c for c in cand if c[2] >= MARK_SPECK_FRAC * median]
    else:
        kept = []
    return [(x, y, s) for x, y, s, _ in kept], solid - sum(1 for c in kept if c[3])


def choose_plate(gray) -> tuple[Box, list[tuple[float, float, float]]] | None:
    """The outline holding the most hole marks among empty paper; the smallest such box on a tie."""
    best = None
    for box in find_boxes(gray):
        marks, others = mark_blobs(gray, box)
        if len(marks) < 2 or others > CLUTTER_MAX * len(marks):
            continue
        key = (len(marks), -box.width * box.height)
        if best is None or key > best[0]:
            best = (key, box, marks)
    return (best[1], best[2]) if best else None


def side_total(chains: list[list[float]], model: float | None = None) -> float | str:
    """The one total every chain along a side adds up to, or why there is none.

    A total is believed when two chains on opposite sides agree on it, or when the one chain there agrees with the
    side the model read: a lone chain may be a run between holes rather than edge to edge (`4586-HT`'s `90`), and
    its total is not the plate's.
    """
    sums = [sum(c) for c in chains if c]
    if not sums:
        return "no chain printed along it"
    if max(sums) - min(sums) > MATCH_MM:
        return f"its chains add up to different totals {sorted(round(s, 3) for s in sums)}"
    if len(sums) < 2 and (model is None or abs(sums[0] - model) > MATCH_MM):
        return f"one chain ({sums[0]:g}) and nothing that agrees with it"
    return sums[0]


def places(chains: list[list[float]], total: float) -> list[float]:
    """The points where each chain's numbers meet, measured from the start of the side, merged across chains."""
    pts: list[float] = []
    for c in chains:
        at = 0.0
        for v in c[:-1]:
            at += v
            if 0.0 < at < total and all(abs(at - p) > MATCH_MM for p in pts):
                pts.append(round(at, 3))
    return sorted(pts)


def _place(frac: float, slots: list[float]) -> int | None:
    """The slot (a share of the side) a mark at ``frac`` stands on, if one is near and clearly nearest."""
    if not slots:
        return None
    d = sorted((abs(frac - s), i) for i, s in enumerate(slots))
    if d[0][0] > PLACE_FRAC:
        return None
    if len(d) > 1 and d[0][0] > PLACE_CLEAR * d[1][0]:
        return None
    return d[0][1]


def side_slope(gray, box: Box) -> float:
    """How much the outline's horizontal sides fall per pixel across (a faxed page is skewed)."""
    if gray is None or np is None:
        return 0.0
    slopes = []
    for y in (box.y0, box.y1):
        band = gray[max(0, y - 6):y + 7, box.x0 + 10:box.x1 - 10] < INK_LEVEL
        cols = np.nonzero(band.any(axis=0))[0]
        if cols.size < 0.5 * band.shape[1]:
            continue
        ys = np.array([np.nonzero(band[:, c])[0].mean() for c in cols])
        slopes.append(float(np.polyfit(cols.astype(float), ys, 1)[0]))
    return sum(slopes) / len(slopes) if slopes else 0.0


def _numbers(values) -> list[float]:
    out = []
    for v in values or []:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if 0.0 < f < 1e5:
            out.append(f)
    return out


def stitch(box: Box, marks: list[tuple[float, float, float]], reading: dict | None, *,
           slope: float = 0.0, model_size: tuple[float, float] | None = None) -> dict | str:
    """The plate's size and its holes (``[x, y from the top]`` mm), or why they cannot be placed."""
    if not isinstance(reading, dict):
        return "the chains around the plate could not be read"
    top, bottom = _numbers(reading.get("top")), _numbers(reading.get("bottom"))
    left, right = _numbers(reading.get("left")), _numbers(reading.get("right"))
    mw, mh = model_size if model_size else (None, None)
    width, height = side_total([top, bottom], mw), side_total([left, right], mh)
    if isinstance(width, str) or isinstance(height, str):
        return f"width: {width if isinstance(width, str) else 'ok'}; height: {height if isinstance(height, str) else 'ok'}"
    out: dict = {"width": round(width, 3), "height": round(height, 3),
                 "chains": {"top": top, "bottom": bottom, "left": left, "right": right}}
    if not marks:
        out["holes"], out["why_no_holes"] = [], "no hole marks drawn inside the outline"
        return out
    xs, ys = places([top, bottom], width), places([left, right], height)
    cells: dict[tuple[int, int], int] = {}
    for k, (x, y, _s) in enumerate(marks):
        fx = (x - box.x0) / max(1, box.width)
        fy = (y - slope * (x - box.x0) - box.y0) / max(1, box.height)
        cx, cy = _place(fx, [p / width for p in xs]), _place(fy, [p / height for p in ys])
        if cx is None or cy is None:
            out["holes"], out["why_no_holes"] = [], (
                f"a mark at {fx:.2f} across, {fy:.2f} down stands on no printed place "
                f"(across {xs}, down {ys})")
            return out
        if (cx, cy) in cells:
            out["holes"], out["why_no_holes"] = [], "two marks stand on one printed place"
            return out
        cells[(cx, cy)] = k
    out["holes"] = sorted([xs[cx], ys[cy]] for cx, cy in cells)
    return out


def finish(found: dict, diameter: float | None) -> dict:
    """``found`` with the holes' size, refusing holes that would leave the plate or overlap."""
    holes = found.get("holes") or []
    if not holes:
        return found
    if not diameter or diameter <= 0:
        return {**found, "holes": [], "why_no_holes": "no hole size is printed"}
    r = diameter / 2.0
    w, h = found["width"], found["height"]
    if any(not (r < x < w - r and r < y < h - r) for x, y in holes):
        return {**found, "holes": [], "why_no_holes": f"a Ø{diameter:g} hole at a printed place would leave the plate"}
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            if ((holes[i][0] - holes[j][0]) ** 2 + (holes[i][1] - holes[j][1]) ** 2) ** 0.5 < diameter:
                return {**found, "holes": [], "why_no_holes": f"two Ø{diameter:g} holes would overlap"}
    return {**found, "diameter": float(diameter)}


_CHAINS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["top", "bottom", "left", "right", "hole_diameter"],
    "properties": {
        "top": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "bottom": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "left": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "right": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "hole_diameter": {"type": ["number", "null"]},
    },
}
_CHAINS_PROMPT = (
    "This is a crop of an engineering drawing: one flat plate (the rectangle in the middle), with small circles "
    "(holes) inside it and dimension numbers printed around it. Read only PRINTED numbers.\n"
    "top: the numbers of the dimension line printed ABOVE the rectangle, from left to right ([] if none).\n"
    "bottom: the numbers printed BELOW it, from left to right.\n"
    "left: the numbers printed to the LEFT of it, from top to bottom.\n"
    "right: the numbers printed to the RIGHT of it, from top to bottom.\n"
    "hole_diameter: the diameter printed for the holes (a number with φ or Ø), or null if none is printed here."
)
_SIZE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["hole_diameter"],
    "properties": {"hole_diameter": {"type": ["number", "null"]}},
}
_SIZE_PROMPT = (
    "This is a page of an engineering drawing or order sheet. Does it state one diameter for the holes of its "
    "plates -- for example '穴は13φ', 'φ13', '13φ穴', '4-φ9'? Reply with that number as hole_diameter, or null "
    "if the page states none. Read only what is printed."
)
#: The crop around the outline, as a share of its size on every side: the chains are printed outside it.
CROP_PAD = 0.6
#: A crop is sent at the page's own resolution, never enlarged (`bar_face`: 2x lost holes).
CROP_MAX_SIDE = 2400


def crop_b64(png: Path, box: Box) -> str | None:
    """The outline and the numbers printed around it, at the page's own resolution, as base64 PNG."""
    try:
        from PIL import Image

        with Image.open(png) as im:
            im = im.convert("L")
            w, h = im.size
            px, py = CROP_PAD * box.width, CROP_PAD * box.height
            im = im.crop((max(0, int(box.x0 - px)), max(0, int(box.y0 - py)),
                          min(w, int(box.x1 + px)), min(h, int(box.y1 + py))))
            if max(im.size) > CROP_MAX_SIDE:
                im.thumbnail((CROP_MAX_SIDE, CROP_MAX_SIDE), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def plate_chains_enabled() -> bool:
    """On by default; ``FACTORY_PLATE_CHAINS=0`` never reads a plate this way."""
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_PLATE_CHAINS", default=True)


async def read_plate(png: Path, *, sheet: Path | None = None, origin: tuple[int, int] | None = None,
                     model_size: tuple[float, float] | None = None) -> dict | str:
    """The plate's printed size and its holes, stitched from the page's pixels and the chains around it, or why not.

    ``sheet`` is the whole page when ``png`` is a crop of one part, and ``origin`` where the crop sits on it: the
    chains are read off the page, because a part crop can cut through them (KS-452: the top chain's numbers were
    half outside the crop and read as 300 for 308), and a hole size written once for every part on the sheet
    (`穴は13φ`) is in neither crop.
    """
    import bend_look as BL

    gray = _gray(png)
    got = choose_plate(gray)
    if got is None:
        return "no plate outline with hole marks found"
    box, marks = got
    if sheet is not None and origin is not None:
        ox, oy = int(origin[0]), int(origin[1])
        img = crop_b64(sheet, Box(box.x0 + ox, box.y0 + oy, box.x1 + ox, box.y1 + oy))
    else:
        img = crop_b64(png, box)
    if img is None:
        return "the plate could not be cropped"
    reading = await BL._ask_json(png, _CHAINS_PROMPT, _CHAINS_SCHEMA, "plate_chains", 500, image_b64=img)
    found = stitch(box, marks, reading, slope=side_slope(gray, box), model_size=model_size)
    if isinstance(found, str):
        return found
    found["marks"] = len(marks)
    diameter = BL._positive((reading or {}).get("hole_diameter"))
    if found.get("holes") and diameter is None and sheet is not None:
        size = await BL._ask_json(sheet, _SIZE_PROMPT, _SIZE_SCHEMA, "hole_size", 60)
        diameter = BL._positive((size or {}).get("hole_diameter"))
        found["diameter_from"] = "sheet"
    return finish(found, diameter)


#: Where a hole came from when it is a guess -- replaced by the holes the page's own marks and chains place.
_GUESSED = frozenset({"", "vlm_proposed", "midline_default", "pitch_centred", "callout_layout", "chain_grid",
                      "snapped"})


def apply_to_ir(ir: dict, found: dict) -> dict:
    """The plate in ``ir`` given the size its chains add up to and the holes its marks stand on.

    Only for one rectangle. The size is written as the rectangle's and as `chain_sum` dimensions on it (the model's
    own `.w` / `.h` that disagree are dropped). Holes are replaced only when every mark was placed and a size is
    printed: the model's guessed holes go (KS-452: a Ø25 "hole" that was the `25` of a chain), holes read off the
    sheet stay unless a placed hole stands on them.
    """
    ents = [e for e in ir.get("entities") or [] if isinstance(e, dict)]
    rects = [e for e in ents if e.get("kind") == "rect"]
    if len(rects) != 1 or not isinstance(found, dict):
        return ir
    rect = rects[0]
    pid = str(rect.get("id") or "plate")
    w, h = float(found["width"]), float(found["height"])
    try:
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        was = [float(rect.get("width") or 0), float(rect.get("height") or 0)]
    except (TypeError, ValueError):
        return ir
    out = dict(ir)
    out["entities"] = [{**e, "width": w, "height": h} if e is rect else e for e in ir.get("entities") or []]
    dims = []
    for d in ir.get("dimensions") or []:
        root, _, prop = str((d or {}).get("target") or "").partition(".") if isinstance(d, dict) else ("", "", "")
        if root == pid and prop.lower() in ("w", "h", "width", "height"):
            continue
        dims.append(d)
    dims += [{"type": "linear", "id": f"{pid}_chain_w", "value": w, "target": f"{pid}.w", "source": "chain_sum"},
             {"type": "linear", "id": f"{pid}_chain_h", "value": h, "target": f"{pid}.h", "source": "chain_sum"}]
    out["dimensions"] = dims
    holes = found.get("holes") or []
    diameter = found.get("diameter")
    record = {"from": was, "to": [w, h], "holes": 0, "marks": int(found.get("marks") or 0)}
    if holes and diameter:
        placed = [[round(x0 + x, 3), round(y0 + h - y, 3)] for x, y in holes]
        r = float(diameter)

        def _under_a_placed_hole(f: dict) -> bool:
            try:
                fx, fy = float(f["center"][0]), float(f["center"][1])
            except (KeyError, TypeError, ValueError, IndexError):
                return False
            return any((fx - px) ** 2 + (fy - py) ** 2 <= r ** 2 for px, py in placed)

        kept = [f for f in ir.get("features") or []
                if not (isinstance(f, dict) and f.get("kind") == "hole"
                        and (str(f.get("position_source") or "") in _GUESSED or _under_a_placed_hole(f)))]
        used = {str(f.get("id") or "") for f in kept if isinstance(f, dict)}
        new = []
        n = 0
        for c in placed:
            n += 1
            while f"hc{n}" in used:
                n += 1
            new.append({"kind": "hole", "id": f"hc{n}", "center": c, "diameter": r,
                        "position_source": "margin_pitch_chain"})
        out["features"] = [*kept, *new]
        record.update(holes=len(new), diameter=r, diameter_from=found.get("diameter_from") or "plate")
    elif found.get("why_no_holes"):
        record["why_no_holes"] = found["why_no_holes"]
    meta = dict(out.get("metadata") or {})
    meta["plate_from_chains"] = record
    out["metadata"] = meta
    return out
