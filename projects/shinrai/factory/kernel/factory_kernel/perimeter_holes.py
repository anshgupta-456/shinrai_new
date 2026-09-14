"""Place a perimeter hole pattern that the sheet DESCRIBES and DIMENSIONS.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-14 on 452-260702-100-KS-452 page 1, second plate. `detect_circles`
returns raw_count 0 on that fax -- no circle candidates at all -- so nothing in the ink
locates these holes and no CV lane ever could. What the sheet does carry, through the
doc lane, is a complete statement of them: twelve holes in a rectangular perimeter, three
to a side, corners unoccupied, and two dimension chains that each sum to the 308 mm side:

    74 | 80 | 80 | 74  ->  74, 154, 234     where holes sit ALONG an edge
    25 | 258 | 25      ->  25, 283          the two lines the rows sit ON

Crossed, those give twelve distinct centres, none on a corner. The numbers are the
drawing's own -- this is the chain law the repo already trusts at `chain_sum` rank 5 --
so the holes are LOCATED, not laid out, and they carry `margin_pitch_chain`.

THE COUNT IS THE GUARD. If the chains cannot produce exactly the number of holes the
description states, nothing is placed at all. A pattern that half-resolves is precisely
the case that puts cuts where nobody drew them -- `_repair_hole_count` laying twelve
holes in a row on an 80 x 80 flange (2026-09-12), the 152-hole runaway before it -- and
the operator is far better served by the `feature_count_underfit` they already get than
by eight holes presented as twelve.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: How closely a chain must add up to the side it claims to span. Chains are read off a
#: fax and the doc lane rounds; a tenth of a percent is tighter than any real drawing
#: error and far looser than a coincidence.
CHAIN_TOLERANCE = 0.002

#: Terms of a chain, as a drawing writes one: `74 | 80 | 80 | 74`, `25 + 258 + 25`.
#: A chain is CONTIGUOUS -- the separators are all that may stand between its terms, or
#: any run of numbers anywhere in the document could be added up until something fitted.
_CHAIN = re.compile(
    r"(\d+(?:\.\d+)?)(?:\s*(?:mm)?\s*(?:\([^)\n]{0,24}\))?\s*[|+｜＋]\s*"
    r"(\d+(?:\.\d+)?))+(?:\s*mm)?"
)
_TERM = re.compile(r"\d+(?:\.\d+)?")

#: `12 holes arranged in a rectangular perimeter pattern`, `perimeter pattern`, 外周.
_PERIMETER = re.compile(r"perimeter|周囲|外周", re.IGNORECASE)
#: `Top row: 3 holes`, `Left column: 3 holes`, `右列: 3`.
_SIDE_COUNT = re.compile(
    r"\b(top|bottom|left|right)\s*(?:row|column|col|side|edge)?\s*[:：]?\s*"
    r"(\d{1,2})\s*(?:holes?|穴)",
    re.IGNORECASE,
)
#: The total, as `12 holes` anywhere in the same description.
_TOTAL = re.compile(r"(?<!\d)(\d{1,3})\s*holes\b", re.IGNORECASE)
#: `Corners are not occupied by holes`, `no holes at the corners`.
_NO_CORNERS = re.compile(
    r"corners?[^.\n]{0,40}(?:not|no longer|never)\s+occupied"
    r"|no\s+holes?[^.\n]{0,20}corners?"
    r"|隅[^。\n]{0,10}(?:なし|無し)",
    re.IGNORECASE,
)

SIDES = ("top", "bottom", "left", "right")


@dataclass
class PerimeterPattern:
    """A perimeter hole pattern as the sheet describes it."""

    count: int
    per_side: dict[str, int] = field(default_factory=dict)
    corners_occupied: bool = True
    evidence: str = ""


def read_chains(text: str, span: float, *, tolerance: float = CHAIN_TOLERANCE
                ) -> list[list[float]]:
    """Every dimension chain in ``text`` that adds up to ``span``, as its STATIONS.

    `74 | 80 | 80 | 74` against 308 returns `[74, 154, 234]` -- the running totals, minus
    the far edge, which is the side itself rather than a station on it.

    A chain needs at least THREE terms. Two terms that balance (`154 | 154`) say only
    that a side has a middle, which locates nothing and matches almost any pair.
    """
    out: list[list[float]] = []
    if span <= 0 or not text:
        return out
    for match in _CHAIN.finditer(text):
        terms = [float(t) for t in _TERM.findall(match.group(0))]
        if len(terms) < 3 or any(t <= 0 for t in terms):
            continue
        total = sum(terms)
        if abs(total - span) > max(tolerance * span, 0.05):
            continue
        stations: list[float] = []
        running = 0.0
        for term in terms[:-1]:
            running += term
            stations.append(round(running, 4))
        if stations and stations not in out:
            out.append(stations)
    return out


def parse_perimeter_pattern(text: str) -> PerimeterPattern | None:
    """The described perimeter pattern, or ``None`` when it is not one or not placeable.

    Requires BOTH that the sheet calls the arrangement a perimeter and that it says how
    many holes are on each side. "12 holes around the edge" states a count and nothing
    about where they go, which is not something to cut.
    """
    blob = text or ""
    if not _PERIMETER.search(blob):
        return None
    per_side: dict[str, int] = {}
    for match in _SIDE_COUNT.finditer(blob):
        side = match.group(1).lower()
        try:
            n = int(match.group(2))
        except (TypeError, ValueError):
            continue
        if 1 <= n <= 64:
            per_side.setdefault(side, n)
    if len(per_side) < len(SIDES):
        return None
    stated = 0
    for match in _TOTAL.finditer(blob):
        try:
            value = int(match.group(1))
        except (TypeError, ValueError):
            continue
        stated = max(stated, value)
    total = stated or sum(per_side.values())
    return PerimeterPattern(
        count=total,
        per_side=per_side,
        corners_occupied=not bool(_NO_CORNERS.search(blob)),
        evidence=" ".join(blob.split())[:160],
    )


def _symmetric(stations: list[float], span: float) -> bool:
    """Whether a chain's stations sit symmetrically within ``span``.

    A PERIMETER IS SYMMETRIC: its two rows stand the same distance in from opposite
    edges, and its holes run in from both ends of a side alike. That is a property of
    the pattern, not a habit of this drawing, and it is what tells a chain written in
    spatial order from one written in any other.

    MEASURED 2026-09-14 on KS-452 plate B, where two chains both add to 308:

        25 | 258 | 25                        -> 25, 283    the rows, symmetric
        258 (center) + 25 (left) + 25 (right) -> 258, 283   the same three numbers,
                                                            listed as parts rather than
                                                            walked along the side

    Taking the first that balanced put the bottom row at 258 instead of 25.
    """
    if not stations:
        return False
    return abs(stations[0] - (span - stations[-1])) <= max(CHAIN_TOLERANCE * span, 0.05)


def _stations(chains: list[list[float]], want: int, span: float) -> list[float] | None:
    for chain in chains:
        if len(chain) == want and _symmetric(chain, span):
            return chain
    return None


def perimeter_hole_centers(
    width: float,
    height: float,
    text: str,
    pattern: PerimeterPattern | None,
) -> list[tuple[float, float]] | None:
    """The centres of a described perimeter pattern, or ``None`` if it does not resolve.

    Four chains are needed and all four come off the same two statements: where holes sit
    ALONG each edge, and which two lines the rows sit ON. A square plate states each once
    and both axes use it.

    Returns ``None`` -- places NOTHING -- unless the result is exactly the number of holes
    the sheet said it had. See this module's docstring for why that guard is the point.
    """
    if pattern is None or width <= 0 or height <= 0:
        return None
    horizontal = read_chains(text, float(width))
    vertical = read_chains(text, float(height))

    w, h = float(width), float(height)
    along_x = _stations(horizontal, pattern.per_side.get("top", 0), w)
    along_y = _stations(vertical, pattern.per_side.get("left", 0), h)
    lines_y = _stations(vertical, 2, h)      # the bottom and top rows
    lines_x = _stations(horizontal, 2, w)    # the left and right columns
    if not (along_x and along_y and lines_y and lines_x):
        return None

    centers: list[tuple[float, float]] = []
    for x in along_x:
        centers.append((x, lines_y[0]))
        centers.append((x, lines_y[1]))
    for y in along_y:
        centers.append((lines_x[0], y))
        centers.append((lines_x[1], y))

    seen: set[tuple[float, float]] = set()
    unique: list[tuple[float, float]] = []
    corners = {(lines_x[0], lines_y[0]), (lines_x[0], lines_y[1]),
               (lines_x[1], lines_y[0]), (lines_x[1], lines_y[1])}
    for point in centers:
        key = (round(point[0], 3), round(point[1], 3))
        if key in seen:
            continue
        if not pattern.corners_occupied and key in {
            (round(c[0], 3), round(c[1], 3)) for c in corners
        }:
            continue
        seen.add(key)
        unique.append(point)

    if len(unique) != pattern.count:
        return None
    if any(not (0.0 < x < width and 0.0 < y < height) for x, y in unique):
        return None
    return unique


def perimeter_hole_features(
    width: float,
    height: float,
    text: str,
    *,
    diameter: float,
    prefix: str = "ph",
) -> list[dict[str, Any]]:
    """The described perimeter pattern as SketchIR hole features, or ``[]``.

    `margin_pitch_chain` is the provenance: these centres came off dimension chains the
    drawing states, which is the same standing as any other chain-located hole and is
    deliberately NOT one of the "this pipeline chose the place" sources.
    """
    pattern = parse_perimeter_pattern(text)
    centers = perimeter_hole_centers(width, height, text, pattern)
    if not centers or diameter <= 0:
        return []
    return [
        {
            "kind": "hole",
            "id": f"{prefix}{index + 1}",
            "center": [round(x, 3), round(y, 3)],
            "diameter": float(diameter),
            "position_source": "margin_pitch_chain",
        }
        for index, (x, y) in enumerate(centers)
    ]
