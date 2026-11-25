"""Deterministic part-geometry extraction from raster CAD drawings.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE MISSING LANE. Before this module, SketchIR entities could only be derived from
OCR text (``constraint_graph``) or a VLM's JSON. Measured on 68 real customer
drawings: **empty OCR text predicted zero entities in 28 of 28 cases** — with no
text there was no geometry at all, because nothing in the pipeline converted pixels
into shape. ``lines.detect_lines`` samples 24 rows to *count views*; its segments
never became entities, and ``circles.detect_circles`` was wired only to advisory
metadata. This module closes that gap: it recovers the part OUTLINE and its
circular FEATURES straight from the raster.

TRUST LAW (non-negotiable, and the reason this is safe to add):
  * CV owns **topology and relative position** — how many features, and where they
    sit *within the part*, expressed in NORMALISED [0,1] coordinates.
  * CV never owns a **number**. Absolute millimetres come from OCR dimensions or
    the operator. This module cannot invent a dimension because it never emits one:
    ``resolve_scale`` requires a caller-supplied mm reference and returns ``None``
    without one, which becomes an honest clarify rather than fabricated geometry.
  * Everything it produces is a **proposal**, tagged ``source="cv"``, terminating in
    the same deterministic ``verify`` + ``geometry_honesty`` gates as every other
    lane. Recall is the bar here; exactness is verification's job.

Design rules mirror ``circles.py``:
  * Every spatial threshold is a FRACTION of the image short side — a 960px sketch
    and a 3000px scan behave identically. No absolute pixel constant below.
  * Env-overridable knobs, defaults chosen as conservative starting points.
  * Graceful degradation: no OpenCV → ``available=False`` and callers keep their
    current behaviour. Purely additive; it cannot break an existing deploy.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: See ``circles.CV_IMPORT_ERROR`` — the absence is recorded, not just tolerated.
CV_IMPORT_ERROR = ""

try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover — additive; callers fall back to OCR/VLM
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

from .circles import DetectedCircle, detect_circles


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


ENABLED = os.environ.get("FACTORY_CV_GEOMETRY", "1") == "1"

# A contour covering more than this fraction of the page is the drawing FRAME or
# border, not the part. Engineering sheets are drawn inside a ruled border.
MAX_AREA_FRAC = _frac("FACTORY_CVG_MAX_AREA_FRAC", 0.82)
# Area alone does NOT separate a sheet frame from a large part — measured on real
# customer drawings, frames occupy 0.76–0.81 of the page with an aspect of ~1.41
# (A-series paper), which reads as a perfectly plausible plate. The reliable
# signal is SPAN: a frame reaches near the page edge on BOTH axes at once. A real
# part that is wide is not also full-height, and vice versa. Rejecting on
# both-axis span catches frames that any area threshold lets through — and a
# frame accepted as a part is precisely how this lane would fabricate a
# convincing false-ready result.
MAX_SPAN_FRAC = _frac("FACTORY_CVG_MAX_SPAN_FRAC", 0.85)
# Below this it is a dimension arrow, a letter, or noise — not the part outline.
MIN_AREA_FRAC = _frac("FACTORY_CVG_MIN_AREA_FRAC", 0.012)
# Title blocks and dimension rails are extreme rectangles; a real part outline is
# not 12:1. Applied to the contour's bounding box.
MAX_ASPECT = _frac("FACTORY_CVG_MAX_ASPECT", 8.0)
# Polygon simplification, as a fraction of the contour perimeter.
APPROX_EPS_FRAC = _frac("FACTORY_CVG_APPROX_EPS", 0.012)
# A contour filling this much of its own bounding box is treated as rectangular.
RECT_FILL_MIN = _frac("FACTORY_CVG_RECT_FILL", 0.86)
# Morphological closing kernel, fraction of short side — bridges scan gaps in a
# drawn outline so `findContours` sees one closed shape rather than dashes.
CLOSE_FRAC = _frac("FACTORY_CVG_CLOSE_FRAC", 0.004)
#: A contour hugging ALL FOUR page edges is the sheet BORDER, not the part. JIS sheets
#: rule two or three concentric frames; the OUTER one spans both axes and was already
#: rejected, but the INNER one measured 1378x898 on a 1500x1060 page -- 0.92 of the
#: width and 0.85 of the height -- and the "spans the page on BOTH axes" test needs
#: both, so it survived and won on area. Every reading downstream was then taken
#: against the frame: RK01-00-002 reported its part as 1.53:1 when the plate it draws
#: is 0.47:1 (MEASURED 2026-09-11). A frame is defined by WHERE it sits, not how big
#: it is, so that is what this measures.
BORDER_MARGIN_FRAC = _frac("FACTORY_CVG_BORDER_MARGIN", 0.12)
#: How far a candidate's width:height may sit from the extent the drawing states
#: before it stops being a candidate for THAT part. Used only when the caller knows
#: the read extent; without it nothing is filtered.
EXPECT_ASPECT_TOL = _frac("FACTORY_CVG_EXPECT_ASPECT_TOL", 0.25)
#: Within this of the stated aspect a candidate AGREES, and the area floor below is
#: taken from the agreeing candidates only. The floor exists so a small blob with a
#: lucky aspect cannot beat the part; taken from the largest candidate of all it was
#: set by the sheet FRAME, and the part fell under it. MEASURED 2026-09-12 on
#: 590-260625-9253-MH: a fax frame at 0.519 of the page (aspect 0.92) set the floor,
#: the a plate at 0.039 (aspect 0.801 against a stated 0.800) was ineligible, and
#: the frame was modelled as the part.
EXPECT_ASPECT_TIGHT = _frac("FACTORY_CVG_EXPECT_ASPECT_TIGHT", 0.05)
#: A candidate must hold this share of the largest in-tolerance candidate's area
#: before its aspect agreement can win, so a small blob cannot outrank the part.
ASPECT_PICK_AREA_FLOOR = _frac("FACTORY_CVG_ASPECT_AREA_FLOOR", 0.30)
#: A candidate whose box overlaps the ink/vector outline prior by at least this IoU is
#: "where the ink says the part is"; below it, it is something else on the sheet.
PRIOR_IOU_MIN = _frac("FACTORY_CVG_PRIOR_IOU_MIN", 0.50)
#: More corners than a sheet-metal blank plausibly has means the tracer is following
#: ink rather than the part. Such a contour is not a profile, and its bounding box
#: is a better model of the part than its outline is.
PROFILE_MAX_CORNERS = int(_frac("FACTORY_CVG_PROFILE_MAX_CORNERS", 16))
# A hole must sit this far inside the outline bbox (fraction of bbox) to be counted
# as belonging to the part rather than being a nearby callout circle.
HOLE_INSET_FRAC = _frac("FACTORY_CVG_HOLE_INSET", 0.02)


@dataclass
class PartOutline:
    """The part's outer boundary, in NORMALISED page coordinates [0,1]."""

    points: list[tuple[float, float]]          # normalised polygon, page coords
    bbox: tuple[float, float, float, float]    # x0, y0, x1, y1 normalised
    area_frac: float                           # contour area / page area
    is_rectangular: bool
    corner_count: int
    px_bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    is_circular: bool = False
    circularity: float = 0.0

    @property
    def aspect(self) -> float:
        """Width / height of the part, from PIXEL extents.

        Deliberately not computed from ``bbox``: normalising x by page width and y
        by page height divides out the page's own aspect ratio, so a square part on
        a non-square sheet would report a non-unit aspect. Only the pixel bbox
        preserves the part's true proportions — and this ratio is load-bearing, as
        it both derives the second dimension in ``resolve_scale`` and drives
        aspect corroboration.
        """
        w = self.px_bbox[2] - self.px_bbox[0]
        h = self.px_bbox[3] - self.px_bbox[1]
        return (w / h) if h > 0 else 0.0

    @property
    def px_width(self) -> float:
        return self.px_bbox[2] - self.px_bbox[0]

    @property
    def px_height(self) -> float:
        return self.px_bbox[3] - self.px_bbox[1]


@dataclass
class HoleInPart:
    """A circular feature located RELATIVE TO THE PART, not the page.

    ``u``/``v`` are the centre's position inside the outline bounding box, where
    (0,0) is the outline's top-left and (1,1) its bottom-right. This is the form a
    downstream builder needs: multiply by the part's mm extents and you have a hole
    position, with no pixel scale involved.
    """

    u: float
    v: float
    radius_frac: float   # radius / outline bbox short side — a RATIO, never a mm value
    page: int = 1
    #: The measured size in mm, only when the caller supplied the part's mm extent (a
    #: ratio otherwise, as above). Snapped to a printed φ when the sheet prints one.
    diameter_mm: float | None = None
    #: What corroborated a hole found on the RELAXED pass: "station", "printed_phi",
    #: or "" for a hole the production threshold found on its own.
    corroborated_by: str = ""


@dataclass
class CVGeometry:
    available: bool = False          # False = OpenCV missing / unreadable image
    outline: PartOutline | None = None
    holes: list[HoleInPart] = field(default_factory=list)
    raw_circle_count: int = 0
    rejected_contours: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def has_geometry(self) -> bool:
        return self.outline is not None

    def to_metadata(self) -> dict[str, Any]:
        """Compact, JSON-safe provenance for the IR metadata block."""
        return {
            "cv_geometry_available": self.available,
            "cv_outline_found": self.outline is not None,
            "cv_outline_rectangular": bool(self.outline.is_rectangular) if self.outline else False,
            "cv_outline_circular": bool(self.outline.is_circular) if self.outline else False,
            "cv_outline_corners": self.outline.corner_count if self.outline else 0,
            "cv_outline_aspect": round(self.outline.aspect, 4) if self.outline else 0.0,
            "cv_hole_count": len(self.holes),
            "cv_raw_circle_count": self.raw_circle_count,
            "cv_notes": list(self.notes),
        }


def _binarise(img: "np.ndarray") -> "np.ndarray":
    """Ink-as-white binary image, robust to uneven scan illumination.

    Otsu handles clean exports; adaptive thresholding rescues photographed or
    unevenly-lit scans where a global threshold erases faint lines. We take the
    union so a drawing that is clean in one region and washed out in another still
    yields a continuous outline.
    """
    blurred = cv2.GaussianBlur(img, (3, 3), 0)
    _, otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    adaptive = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 8
    )
    return cv2.bitwise_or(otsu, adaptive)


def _bbox_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Intersection over union of two (x0, y0, x1, y1) boxes in the same frame."""
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _prior_plausible(b: tuple[float, float, float, float], w: int, h: int) -> bool:
    """A prior the size of a part: not a sliver, not the sheet, not its frame."""
    x0, y0, x1, y1 = b
    frac = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if not (MIN_AREA_FRAC <= frac <= MAX_AREA_FRAC):
        return False
    if (x1 - x0) > MAX_SPAN_FRAC and (y1 - y0) > MAX_SPAN_FRAC:
        return False
    px, py, pw, ph = int(x0 * w), int(y0 * h), int((x1 - x0) * w), int((y1 - y0) * h)
    return not _is_sheet_border(px, py, pw, ph, w, h)


def _outline_from_bbox(
    b: tuple[float, float, float, float], w: int, h: int
) -> "PartOutline":
    x0, y0, x1, y1 = b
    return PartOutline(
        points=[(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
        bbox=b,
        area_frac=max(0.0, x1 - x0) * max(0.0, y1 - y0),
        is_rectangular=True,
        corner_count=4,
        px_bbox=(x0 * w, y0 * h, x1 * w, y1 * h),
    )


def _is_sheet_border(x: int, y: int, bw: int, bh: int, w: int, h: int) -> bool:
    """Whether this bbox is the ruled sheet frame: close to all four page edges."""
    if w <= 0 or h <= 0:
        return False
    return (
        x <= w * BORDER_MARGIN_FRAC
        and y <= h * BORDER_MARGIN_FRAC
        and (w - (x + bw)) <= w * BORDER_MARGIN_FRAC
        and (h - (y + bh)) <= h * BORDER_MARGIN_FRAC
    )


#: How close two pieces must sit (as a fraction of the page's short side) to be halves
#: of one part cut by a line: the close kernel already bridged small gaps, so pieces
#: of one part touch or nearly touch.
PIECE_ADJACENCY_FRAC = _frac("FACTORY_CVG_PIECE_ADJACENCY", 0.02)
#: How much better (in aspect error) a union must match than the best single candidate
#: to replace it outright; within this, the larger of the two is the part.
UNION_ERR_SLACK = _frac("FACTORY_CVG_UNION_ERR_SLACK", 0.02)


def _union_of_pieces(pieces, expect_aspect: float, best_err: float, w: int, h: int):
    """The union of touching pieces that matches the stated aspect, as a rectangular
    outline with its error and area -- ``(err, outline, area)`` -- or ``None``.

    EVERY CONNECTED SUBSET of two to four of the largest pieces is tried. A centreline
    and an extension line together cut a part into quadrants; growing a union one
    piece at a time stalls at three (an L, which does not fill its box) and never
    reaches the four that do. Eight pieces give at most 154 subsets -- nothing.
    """
    if expect_aspect <= 0 or len(pieces) < 2:
        return None
    from itertools import combinations

    top = sorted(pieces, key=lambda c: -c[1])[:8]
    gap = PIECE_ADJACENCY_FRAC * min(w, h)

    def touch(a, b) -> bool:
        ax0, ay0, ax1, ay1 = a.px_bbox
        bx0, by0, bx1, by1 = b.px_bbox
        return not (ax1 + gap < bx0 or bx1 + gap < ax0 or ay1 + gap < by0 or by1 + gap < ay0)

    def connected(group) -> bool:
        seen, todo = {0}, [0]
        while todo:
            i = todo.pop()
            for j in range(len(group)):
                if j not in seen and touch(group[i][2], group[j][2]):
                    seen.add(j); todo.append(j)
        return len(seen) == len(group)

    best = None
    for k in (2, 3, 4):
        for group in combinations(top, k):
            if not connected(group):
                continue
            x0 = min(g[2].px_bbox[0] for g in group); y0 = min(g[2].px_bbox[1] for g in group)
            x1 = max(g[2].px_bbox[2] for g in group); y1 = max(g[2].px_bbox[3] for g in group)
            bw, bh = x1 - x0, y1 - y0
            if bw <= 0 or bh <= 0:
                continue
            # filled like a RECTANGLE, or it is not pieces of one: an L cut by its
            # centreline fills 0.75 of its box, the halves of a customer sheet's strip 0.99
            fill = sum(g[1] for g in group) / float(bw * bh)
            if fill < RECT_FILL_MIN:
                continue
            err = abs((bw / bh) / expect_aspect - 1.0)
            if err > EXPECT_ASPECT_TOL * 0.5:
                continue
            area = bw * bh
            if best is None or (err, -area) < (best[0], -best[2]):
                best = (err, PartOutline(
                    points=[(x0 / w, y0 / h), (x1 / w, y0 / h), (x1 / w, y1 / h), (x0 / w, y1 / h)],
                    bbox=(x0 / w, y0 / h, x1 / w, y1 / h),
                    area_frac=area / float(w * h), is_rectangular=True, corner_count=4,
                    px_bbox=(float(x0), float(y0), float(x1), float(y1)),
                ), area)
    return best


def _aspect_ratio_either(bw: float, bh: float, expect: float) -> float:
    """``drawn / stated`` for whichever orientation of ``expect`` is nearer to 1.

    A stated width:height and its inverse are the same two numbers; the drawing decides
    which is which. Returns the ratio closer to 1 so a candidate is judged against the
    orientation it actually has, and 0.0 when there is nothing to judge.
    """
    if bh <= 0 or expect <= 0:
        return 0.0
    drawn = bw / bh
    r1 = drawn / expect
    r2 = drawn * expect
    # THE INVERSE ONLY WHEN IT FITS TIGHTLY. A label written the wrong way round is
    # still an exact statement of the two numbers, so the drawing matches its inverse
    # closely or not at all; the loose band belongs to the stated orientation, where a
    # hand sketch or a merged piece earns the slack. Admitting the inverse at the loose
    # band let a header stamp box (1.64) stand in for a plate stated 80 x 150 whose
    # sketch is not to scale (BIN, 2026-09-13) -- the inverse 1.875 was within 25 %.
    if abs(r2 - 1.0) <= EXPECT_ASPECT_TIGHT and abs(r2 - 1.0) < abs(r1 - 1.0):
        return r2
    return r1


#: Two part candidates are THE SAME drawn shape when their boxes overlap this much. A
#: drawn rectangle has an outer and an inner contour -- the two sides of its own stroke --
#: and on 452-260702-100-KS-452 they measure 315x308 and 305x301, an IoU of 0.94.
PART_SAME_SHAPE_IOU = _frac("FACTORY_CVG_PART_SAME_IOU", 0.80)
#: A part may be this much smaller than the biggest part on the page and still be one of
#: its peers. Below it, a candidate beside a part is a detail, a dimension band or a
#: title cell rather than a second part. KS-452's two plates measure 1.45 % and 2.22 % of
#: the page: a ratio of 0.65.
PART_PEER_MIN_AREA_RATIO = _frac("FACTORY_CVG_PART_PEER_RATIO", 0.40)
#: Above this share of ink INSIDE its own border, a candidate is a block of TEXT -- a
#: letterhead, a title block, a parts table -- and not a part. A text block is a big
#: clean rectangle and outranks every part on the page, so without this the biggest
#: candidate on a fax is its letterhead. MEASURED over the eleven-drawing corpus:
#: KS-452's MAIL SHEET letterhead is 21.5 % ink inside, and every real part on every
#: page sits between 2.4 % and 7.6 %.
PART_TEXT_INK_FRAC = _frac("FACTORY_CVG_PART_TEXT_INK", 0.12)
#: How far inside its own border a candidate is sampled, so that its own outline is not
#: counted as ink it contains.
PART_INNER_MARGIN_FRAC = _frac("FACTORY_CVG_PART_INNER_MARGIN", 0.06)


def _box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _boxes_disjoint(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def _x_ranges_disjoint(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> bool:
    """Whether the two boxes occupy separate columns of the page."""
    return a[2] <= b[0] or b[2] <= a[0]


def detect_parts_on_page(
    image_path: "Path | None", *, max_parts: int = 6
) -> tuple[list[PartOutline], list[str]]:
    """Every part DRAWN ON THIS PAGE, not just the biggest one.

    `detect_part_outline` ranks the same candidates and returns one, which is right for
    a sheet that draws one part and wrong for a sheet that draws several. MEASURED
    2026-09-13 on 452-260702-100-KS-452 page 1, which draws two plates side by side --
    308 x 170 and 308 x 308, `x 4` beside each -- and had no part numbers anywhere, so
    the marker-driven catalog saw nothing and the page was read as ONE part. Its two
    hole chains were merged onto that one plate, which is what produced a 3 x 2 grid of
    holes on a sheet that draws seven in a perimeter.

    What makes a set of candidates the page's PARTS, rather than a frame around a part
    or a band beside one:

      * they do not overlap -- a candidate CONTAINING another is a frame, a title block
        or the region a part sits in, never a peer of it;
      * they are of comparable size, because a part drawn beside a part is drawn at the
        same scale, while a detail or a dimension band is much smaller;
      * none of them is a block of TEXT. This is the one that does the work on a fax: a
        letterhead is a big clean rectangle and outranks every part on the page, so
        without it the biggest candidate on KS-452 page 1 is the MAIL SHEET header and
        the two plates never get compared with each other at all. What gives a text
        block away is how much ink stands INSIDE it, away from its own border --
        21.5 % for that letterhead against 2.4-7.6 % for every real part in the corpus.

    Returns ``([], notes)`` for a page that draws one part, so a caller can treat "no
    split" and "not a multi-part page" as the same answer.
    """
    if cv2 is None or np is None or image_path is None:
        return [], ["cv_unavailable"]
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], ["unreadable_image"]
    h, w = img.shape[:2]
    page_area = float(h * w)
    short = float(min(h, w))
    if page_area <= 0 or short <= 0:
        return [], ["degenerate_image"]

    binary = _binarise(img)
    k = max(1, int(round(short * CLOSE_FRAC)))
    if k > 1:
        binary = cv2.morphologyEx(
            binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
        )
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return [], ["no_contours"]

    # The same filters `detect_part_outline` applies, and for the same reasons: the
    # sheet frame, noise, and anything too long and thin to be a part.
    kept: list[tuple[float, PartOutline]] = []
    for contour in contours:
        area = float(cv2.contourArea(contour))
        frac = area / page_area
        if frac > MAX_AREA_FRAC or frac < MIN_AREA_FRAC:
            continue
        x, y, bw, bh = cv2.boundingRect(contour)
        if bw <= 0 or bh <= 0:
            continue
        if (bw / w) > MAX_SPAN_FRAC and (bh / h) > MAX_SPAN_FRAC:
            continue
        if _is_sheet_border(x, y, bw, bh, w, h):
            continue
        if max(bw / bh, bh / bw) > MAX_ASPECT:
            continue
        kept.append((frac, _outline_from_bbox(
            (x / w, y / h, (x + bw) / w, (y + bh) / h), w, h)))
    if len(kept) < 2:
        return [], [f"candidates={len(kept)}"]

    # One drawn rectangle gives two contours, the two sides of its own stroke. Collapse
    # them to the larger, which is the one whose box the part actually spans.
    kept.sort(key=lambda t: t[0], reverse=True)
    merged: list[tuple[float, PartOutline]] = []
    for frac, outline in kept:
        if any(_box_iou(outline.bbox, o.bbox) >= PART_SAME_SHAPE_IOU for _, o in merged):
            continue
        merged.append((frac, outline))

    # A BLOCK OF TEXT IS NOT A PART, however cleanly it is ruled.
    ink = _binarise(img) > 0
    shapes: list[tuple[float, PartOutline]] = []
    for frac, outline in merged:
        bx0, by0, bx1, by1 = (int(round(v)) for v in outline.px_bbox)
        m = max(3, int(PART_INNER_MARGIN_FRAC * min(bx1 - bx0, by1 - by0)))
        sub = ink[by0 + m:by1 - m, bx0 + m:bx1 - m]
        if sub.size and float(sub.mean()) > PART_TEXT_INK_FRAC:
            continue
        shapes.append((frac, outline))
    notes = [f"candidates={len(kept)}", f"shapes={len(merged)}", f"not_text={len(shapes)}"]

    # Peers: the biggest shape left, and everything of comparable size that does not
    # overlap it. A candidate CONTAINING another is a frame, or the region a part sits
    # in; one much smaller than the biggest is a detail. Neither is a peer.
    parts: list[tuple[float, PartOutline]] = []
    for frac, outline in shapes:
        if parts and frac < parts[0][0] * PART_PEER_MIN_AREA_RATIO:
            break                          # smaller than a peer: a detail, not a part
        if any(not _boxes_disjoint(outline.bbox, o.bbox) for _, o in parts):
            continue                       # a frame around one already taken, or inside it
        # SIDE BY SIDE, NOT STACKED. Two views of ONE part are drawn vertically
        # aligned -- that is what an orthographic projection IS, the plan above the
        # elevation sharing its width -- and two separate parts are laid out across the
        # sheet. `pages_are_one_part` records the same trap from the other direction
        # ("called a plan and its section two parts"). MEASURED 2026-09-13: this is the
        # whole difference between KS-452 page 1, whose two plates sit at the same
        # height 800 px apart, and a customer sheet pages 2-4, which are SCREENSHOTS of a CAD
        # dialog whose stacked panels are otherwise perfect part candidates -- 3 false
        # splits out of 4, all of them stacked, none of them side by side.
        if any(not _x_ranges_disjoint(outline.bbox, o.bbox) for _, o in parts):
            continue
        parts.append((frac, outline))
        if len(parts) >= max_parts:
            break
    if len(parts) < 2:
        return [], [*notes, f"peers={len(parts)}"]
    # Left to right, top to bottom -- the order a person reads the sheet in.
    parts.sort(key=lambda t: (round(t[1].bbox[1], 2), t[1].bbox[0]))
    return [o for _, o in parts], [*notes, f"parts={len(parts)}"]


#: A divider rule is at least this share of the page height. MEASURED 2026-10-21 on
#: a customer sheet (three panels): the rules measure 0.69 and 0.51 of the page, while the
#: longest edge of any part on it is 0.44 -- so length alone is close to a coin toss, and the
#: test below (isolation) does the real work.
PANEL_RULE_MIN_HEIGHT_FRAC = _frac("FACTORY_CVG_PANEL_RULE_MIN_H", 0.45)
#: Panels narrower than this share of the page are a margin, not a panel.
PANEL_MIN_WIDTH_FRAC = _frac("FACTORY_CVG_PANEL_MIN_W", 0.10)
#: A panel needs this share of the PAGE as ink to count as having a drawing in it.
PANEL_MIN_INK_FRAC = _frac("FACTORY_CVG_PANEL_MIN_INK", 0.0012)
#: The page border zone ignored when measuring a panel's content: sheet stamps, the NO./date
#: strip and the company name run along it and are not the part.
PANEL_BORDER_FRAC = _frac("FACTORY_CVG_PANEL_BORDER", 0.04)


def detect_panels_on_page(
    image_path: "Path | None", *, max_panels: int = 6
) -> tuple[list[PartOutline], list[str]]:
    """The panels a sheet is RULED into, one per part, or ``([], notes)``.

    A common shop layout draws several parts side by side and separates them with full-height
    vertical rules. MEASURED 2026-10-21 on a customer sheet: a a strip, a 500 x 30
    strip and a 420 x 507 bent plate, divided by two rules. The contour splitter
    (`detect_parts_on_page`) found nothing -- the three parts differ too much in size and
    aspect to be "peers" -- so the whole sheet was read as ONE part from garbled text, and
    the L-shaped solid that came back (a 228 mm leg from the date `2/28`, a 23 mm gauge from
    `2.3`) resembled none of them.

    WHAT MAKES A LINE A DIVIDER and not an edge of a part: it is long, thin, away from the
    page border, and ISOLATED -- nothing is attached to either end. A part's edge ends in
    the part's horizontal edge, and that is the whole difference between a rule and a tall
    strip. Panels between rules (and the page edges) count only when each is wide enough and
    holds a drawing.

    This answers "where are the panels"; whether the page really draws several parts is
    corroborated by the caller (the model's own count).
    """
    if cv2 is None or np is None or image_path is None:
        return [], ["cv_unavailable"]
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], ["unreadable_image"]
    h, w = img.shape[:2]
    if h <= 0 or w <= 0:
        return [], ["degenerate_image"]
    ink = (_binarise(img) > 0).astype(np.uint8)
    k = max(3, int(PANEL_RULE_MIN_HEIGHT_FRAC * h))
    vert = cv2.morphologyEx(ink * 255, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k)))
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(vert, connectivity=8)
    reach = max(6, int(0.03 * w))
    rules: list[tuple[float, int, int]] = []          # (x centre, y0, y1)
    for i in range(1, n):
        x, y, bw, bh, _a = (int(v) for v in stats[i])
        if bh < PANEL_RULE_MIN_HEIGHT_FRAC * h or bw > 0.02 * w:
            continue
        if not (0.06 * w <= x <= 0.94 * w):
            continue
        cx = x + bw // 2
        # ISOLATED: no horizontal ink beside either end of the line.
        isolated = True
        for yy in (y + 2, y + bh - 3):
            left = ink[max(0, yy - 1):yy + 2, max(0, x - reach):max(0, x - 3)]
            right = ink[max(0, yy - 1):yy + 2, min(w, x + bw + 3):min(w, x + bw + reach)]
            if (left.size and float(left.max(axis=0).mean()) > 0.5) or (
                right.size and float(right.max(axis=0).mean()) > 0.5
            ):
                isolated = False
        if isolated:
            rules.append((float(cx), y, y + bh))
    notes = [f"rules={len(rules)}"]
    if not rules:
        return _stacked_panels(ink, h, w, notes, max_panels)
    rules.sort()
    xs: list[float] = []
    for cx, _y0, _y1 in rules:
        if xs and cx - xs[-1] < 0.03 * w:
            continue                     # the same rule twice (both edges of one stroke)
        xs.append(cx)
    edges = [0.0, *xs, float(w)]
    bx, by = int(PANEL_BORDER_FRAC * w), int(PANEL_BORDER_FRAC * h)
    panels: list[PartOutline] = []
    for a, b in zip(edges[:-1], edges[1:]):
        x0, x1 = int(max(a, bx) + (3 if a > 0 else 0)), int(min(b, w - bx) - (3 if b < w else 0))
        if x1 - x0 < PANEL_MIN_WIDTH_FRAC * w:
            continue
        sub = ink[by:h - by, x0:x1]
        if sub.size == 0 or float(sub.sum()) < PANEL_MIN_INK_FRAC * h * w:
            continue
        ys, xs_ = np.nonzero(sub)
        px0, px1 = x0 + int(xs_.min()), x0 + int(xs_.max()) + 1
        py0, py1 = by + int(ys.min()), by + int(ys.max()) + 1
        panels.append(_outline_from_bbox((px0 / w, py0 / h, px1 / w, py1 / h), w, h))
        if len(panels) >= max_panels:
            break
    if len(panels) < 2:
        return [], [*notes, f"panels={len(panels)}"]
    return panels, [*notes, f"panels={len(panels)}"]


#: A stacked-panel rule is at least this share of the page WIDTH (it divides the sheet's frame).
PANEL_STACK_RULE_MIN_WIDTH_FRAC = _frac("FACTORY_CVG_PANEL_STACK_RULE_MIN_W", 0.45)
#: A hand-ruled line drifts; it is a rule while it stays within this share of the page height.
PANEL_STACK_RULE_MAX_DRIFT_FRAC = _frac("FACTORY_CVG_PANEL_STACK_RULE_DRIFT", 0.04)


def _stacked_panels(ink: "np.ndarray", h: int, w: int, notes: list[str], max_panels: int):
    """The panels a sheet is ruled into by long HORIZONTAL lines, top to bottom.

    The same layout as `detect_panels_on_page` turned a quarter: a faxed order sheet draws
    one part above another and separates them with a hand-ruled line. MEASURED 2026-10-24 on
    a customer fax: two parts (150 x 90 above 120 x 125) divided by one slightly slanted rule;
    no vertical rule exists, so the sheet was read as ONE part and the model returned both
    parts' holes on the first.

    Differences from the vertical case, all measured on that sheet: a hand-drawn rule is not
    row-aligned, so the strokes are first thickened and then opened with a short kernel; the
    sheet's own ruled FRAME bounds the panels (otherwise the letterhead above it becomes part
    of the first panel); and a rule counts only when no tall vertical stroke touches its ends
    (a part's top edge is closed by the part's sides, a divider is not).
    """
    if cv2 is None or np is None:
        return [], notes
    thick = cv2.dilate(ink * 255, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5)))
    kw = max(15, int(0.03 * w))
    flat = cv2.morphologyEx(thick, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1)))
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(flat, connectivity=8)
    near = max(3, int(0.003 * w))
    tall = max(8, int(0.05 * h))
    rules: list[tuple[float, int, int]] = []              # (y centre, x0, x1)
    for i in range(1, n):
        x, y, bw, bh, _a = (int(v) for v in stats[i])
        if bw < PANEL_STACK_RULE_MIN_WIDTH_FRAC * w or bh > PANEL_STACK_RULE_MAX_DRIFT_FRAC * h:
            continue
        if not (0.06 * h <= y <= 0.94 * h):
            continue
        attached = False
        for ex in (x, x + bw - 1):
            win = ink[max(0, y - tall):min(h, y + bh + tall), max(0, ex - near):min(w, ex + near + 1)]
            if win.size and int(win.max(axis=1).sum()) >= tall:
                attached = True
        if not attached:
            rules.append((y + bh / 2.0, x, x + bw))
    # A divider belongs to a FRAME: a tall stroke stands just beyond each end and spans the rule.
    # The letterhead's underline is isolated too, and no stroke stands beside it.
    reach = max(6, int(0.05 * w))
    # a scanned or faxed frame leans a little: widen the strokes before asking for a tall run
    lean = max(3, int(0.006 * w)) | 1
    wide = cv2.dilate(ink * 255, cv2.getStructuringElement(cv2.MORPH_RECT, (lean, 1)))
    tallv = cv2.morphologyEx(wide, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(0.25 * h)))))
    nv, _l2, sv, _c2 = cv2.connectedComponentsWithStats(tallv, connectivity=8)
    strokes = [tuple(int(v) for v in sv[i][:4]) for i in range(1, nv)]

    def _frame_side(cx: float, cy: float, lo: int, hi: int):
        found = [(y, y + bh, x + bw // 2) for x, y, bw, bh in strokes if lo <= x + bw // 2 <= hi and y <= cy <= y + bh]
        return max(found, key=lambda t: t[1] - t[0]) if found else None   # the frame is the longest stroke there

    framed: list[tuple[float, int, int, tuple, tuple]] = []
    for cy, x0, x1 in rules:
        left = _frame_side(x0, cy, max(0, x0 - reach), x0 + near)
        right = _frame_side(x1, cy, x1 - near, min(w, x1 + reach))
        if left and right:
            framed.append((cy, x0, x1, left, right))
    notes = [*notes, f"stack_rules={len(rules)}", f"framed={len(framed)}"]
    if not framed:
        return [], notes
    framed.sort()
    ys: list[float] = []
    for cy, *_rest in framed:
        if ys and cy - ys[-1] < 0.03 * h:
            continue
        ys.append(cy)
    top = max(int(PANEL_BORDER_FRAC * h), max(max(f[3][0], f[4][0]) for f in framed) + 3)
    bottom = min(h - int(PANEL_BORDER_FRAC * h), min(min(f[3][1], f[4][1]) for f in framed) - 3)
    edges = [float(top), *ys, float(bottom)]
    bx = max(int(PANEL_BORDER_FRAC * w), max(f[3][2] for f in framed) + 4)
    ex = min(w - int(PANEL_BORDER_FRAC * w), min(f[4][2] for f in framed) - 4)
    panels: list[PartOutline] = []
    for a, b in zip(edges[:-1], edges[1:]):
        y0, y1 = int(a + (3 if a > top else 0)), int(b - (3 if b < bottom else 0))
        if y1 - y0 < PANEL_MIN_WIDTH_FRAC * h:
            continue
        sub = ink[y0:y1, bx:ex]
        if sub.size == 0 or float(sub.sum()) < PANEL_MIN_INK_FRAC * h * w:
            continue
        yy, xx = np.nonzero(sub)
        px0, px1 = bx + int(xx.min()), bx + int(xx.max()) + 1
        py0, py1 = y0 + int(yy.min()), y0 + int(yy.max()) + 1
        panels.append(_outline_from_bbox((px0 / w, py0 / h, px1 / w, py1 / h), w, h))
        if len(panels) >= max_panels:
            break
    notes = [*notes, f"panels={len(panels)}", f"edges={[round(e) for e in edges]}"]
    return (panels if len(panels) >= 2 else []), notes


def detect_part_outline(
    image_path: Path | None, *, expect_aspect: float | None = None,
    prior_bbox: tuple[float, float, float, float] | None = None,
) -> tuple[PartOutline | None, int, list[str]]:
    """Find the part's outer boundary. Returns (outline, rejected_count, notes).

    ``prior_bbox`` is where another lane has ALREADY found the part -- the thick-line
    face or the vector outline, in page fractions. When given, only candidates that
    overlap it count, and a union of pieces that does not overlap it is refused.
    MEASURED 2026-09-12 on a quotation form: the form's drawing cell -- a 0.97-aspect
    rectangle of adjacent pieces cut by the dimension lines -- was unioned into the
    "part" of an a flange, every hole was then measured at a scale 15x too small
    (Ø0.6 mm), and the extent binder reported the plate as 2.9 x 3.1. The sidecar
    beside that page had the flange at [0.35, 0.46, 0.65, 0.69] the whole time.

    Strategy: binarise → close small gaps → external contours → reject the page
    frame (too large), noise (too small) and title-block/dimension rails (too
    extreme an aspect) → keep the largest survivor. The largest closed non-frame
    shape on an engineering drawing is the part; that is what the border exists to
    frame.

    ``expect_aspect`` is the width:height the DRAWING states for this part. When the
    caller knows it, a candidate whose bbox disagrees is not this part, and the
    largest AGREEING candidate wins instead of the largest candidate overall. That
    matters because the morphological close merges a part with the dimension and
    extension lines around it: on RK01-00-002 the merged cluster measured 491x528
    (0.93:1) and outweighed the plate itself at 191x403 (0.474:1) against a stated
    38x80 (0.475:1). The shape is not consulted -- only the extent -- so an L, a T
    or a hexagon is selected on exactly the same evidence as a rectangle.
    Without the hint nothing is filtered and the old largest-survivor rule stands.
    """
    notes: list[str] = []
    if cv2 is None or np is None or image_path is None or not Path(image_path).is_file():
        return None, 0, ["cv_unavailable"]

    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None, 0, ["unreadable_image"]

    h, w = img.shape[:2]
    page_area = float(h * w)
    short = float(min(h, w))
    if page_area <= 0 or short <= 0:
        return None, 0, ["degenerate_image"]

    binary = _binarise(img)
    k = max(1, int(round(short * CLOSE_FRAC)))
    if k > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)

    # RETR_LIST, not RETR_EXTERNAL: engineering sheets draw a ruled border around
    # everything, so the part is a CHILD contour. Asking only for outermost
    # contours returns the sheet frame and nothing else — the part is invisible.
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 0, ["no_contours"]

    # Every candidate is kept and ranked at the end. A running largest-wins cannot
    # express 'the one that best matches what the drawing says', and on a ruled sheet
    # the title block is a large clean rectangle that outweighs the part.
    candidates: list[tuple[float, float, PartOutline]] = []  # (aspect_err, area, outline)
    rejected_pieces: list[tuple[float, float, PartOutline]] = []  # off-aspect, kept for unions
    rejected = 0
    for contour in contours:
        area = float(cv2.contourArea(contour))
        frac = area / page_area
        if frac > MAX_AREA_FRAC:
            rejected += 1
            continue                      # the sheet border/frame
        if frac < MIN_AREA_FRAC:
            rejected += 1
            continue                      # noise, glyphs, arrowheads
        x, y, bw, bh = cv2.boundingRect(contour)
        if bw <= 0 or bh <= 0:
            rejected += 1
            continue
        if (bw / w) > MAX_SPAN_FRAC and (bh / h) > MAX_SPAN_FRAC:
            rejected += 1
            continue                      # spans the page on both axes → sheet frame
        if _is_sheet_border(x, y, bw, bh, w, h):
            rejected += 1
            continue                      # a ruled frame, however large or small
        aspect = max(bw / bh, bh / bw)
        if aspect > MAX_ASPECT:
            rejected += 1
            continue                      # title block, dimension rail, table row
        if expect_aspect is not None and expect_aspect > 0:
            # EITHER ORIENTATION. The sheet states two numbers; which of them is the
            # width is exactly what a swapped label gets wrong, and the drawing is the
            # evidence that settles it -- so the drawing may not be filtered by the
            # label's guess. MEASURED 2026-09-12 on 590-260625-9253-MH: the doc lane
            # wrote `Overall Width: 50, Height: 40` for a plate drawn 40 wide and 50
            # tall; expecting 1.25 rejected the plate (0.80) and kept a cluster at 0.98.
            ratio = _aspect_ratio_either(bw, bh, expect_aspect)
            if not (1.0 - EXPECT_ASPECT_TOL) <= ratio <= (1.0 + EXPECT_ASPECT_TOL):
                rejected += 1
                # kept aside: a piece of the part cut off by a line crossing it
                rejected_pieces.append((abs(ratio - 1.0), area, PartOutline(
                    points=[(x / w, y / h), ((x + bw) / w, y / h),
                            ((x + bw) / w, (y + bh) / h), (x / w, (y + bh) / h)],
                    bbox=(x / w, y / h, (x + bw) / w, (y + bh) / h),
                    area_frac=frac, is_rectangular=True, corner_count=4,
                    px_bbox=(float(x), float(y), float(x + bw), float(y + bh)),
                )))
                continue                  # not the extent the drawing states

        perimeter = float(cv2.arcLength(contour, True))
        approx = cv2.approxPolyDP(contour, APPROX_EPS_FRAC * perimeter, True)
        pts = [(float(p[0][0]), float(p[0][1])) for p in approx]
        rect_fill = area / float(bw * bh) if bw * bh else 0.0
        # Circularity 4πA/P² ≈ 1 for a true circle; flanges often ≈ 0.85–1.0.
        circularity = (4.0 * 3.141592653589793 * area / (perimeter * perimeter)) if perimeter > 0 else 0.0
        aspect_wh = (bw / bh) if bh > 0 else 0.0
        is_circ = (
            circularity >= 0.78
            and 0.85 <= aspect_wh <= 1.18
            and not (len(pts) == 4 and rect_fill >= RECT_FILL_MIN)
        )
        aspect_err = (
            abs(_aspect_ratio_either(bw, bh, expect_aspect) - 1.0)
            if (expect_aspect and bh > 0) else 0.0
        )
        candidates.append((aspect_err, area, PartOutline(
            points=[(px / w, py / h) for px, py in pts],
            bbox=(x / w, y / h, (x + bw) / w, (y + bh) / h),
            area_frac=frac,
            # HOW MUCH OF ITS BOX THE SHAPE FILLS, not how many vertices the tracer
            # emitted. Every line that touches the part's edge -- centrelines,
            # witness lines, a leader -- makes the tracer dart inward and back, so a
            # plain rectangle came back with 28 vertices, failed `len(pts) == 4`, and
            # was modelled as a 28-sided star that its own holes fell outside of
            # (MEASURED 2026-09-11, RK01-00-002: rect_fill 0.915). Vertex count is a
            # property of the TRACING; fill is a property of the SHAPE. An L still
            # fills about 0.75 of its box and a T about 0.6, so both stay polygons.
            is_rectangular=bool(rect_fill >= RECT_FILL_MIN),
            corner_count=len(pts),
            px_bbox=(float(x), float(y), float(x + bw), float(y + bh)),
            is_circular=is_circ,
            circularity=float(circularity),
        )))

    if not candidates:
        notes.append("no_outline_candidate")
        if expect_aspect is not None:
            notes.append("expect_aspect=%.3f" % expect_aspect)
        return None, rejected, notes

    prior_used = False
    if prior_bbox is not None:
        # THE INK SAYS WHERE THE PART IS. Overlap with the prior is asked before the
        # aspect ranking, so a form cell with the right proportions cannot outrank the
        # part that another lane has already traced. A prior that overlaps NO candidate
        # is a stale or wrong sidecar, and it changes nothing -- it is noted, not obeyed.
        scored = [(c, _bbox_iou(c[2].bbox, prior_bbox)) for c in candidates]
        agreeing = [c for c, iou in scored if iou >= PRIOR_IOU_MIN]
        notes.append("outline_prior_iou=%.2f" % max((iou for _c, iou in scored), default=0.0))
        if agreeing:
            candidates = agreeing
            prior_used = True
            notes.append("outline_prior_used")
        else:
            notes.append("outline_prior_unmatched")
            if _prior_plausible(prior_bbox, w, h):
                # NOTHING THE CONTOUR LANE CAN SEE IS THE PART, and the ink lane has
                # already traced it. On the measured form the part's interior was cut
                # by its own centrelines, the bolt circle and a diagonal into slivers
                # under MIN_AREA_FRAC, and its outer boundary was fused with the
                # dimension lines into a cluster twice its size (best IoU 0.28). Every
                # candidate left was a form cell. The traced face is the outline; a
                # prior too small or too large to be a part is noted and ignored.
                notes.append("outline_prior_adopted")
                return _outline_from_bbox(prior_bbox, w, h), rejected, notes

    if expect_aspect is not None and expect_aspect > 0:
        # Closest to what the drawing SAYS wins, not biggest. A title block is a large,
        # clean rectangle sitting in the corner of every sheet, and for a wide part it
        # passes the same tolerance band as the part itself; the part is the one whose
        # proportions actually match. The area floor keeps a small blob with a lucky
        # aspect from beating it.
        # The floor is set by the largest candidate that AGREES with the sheet, so the
        # frame -- which never agrees, and is always the largest -- cannot set it.
        agreeing = [c for c in candidates if c[0] <= EXPECT_ASPECT_TIGHT] or candidates
        floor = max(area for _e, area, _o in agreeing) * ASPECT_PICK_AREA_FLOOR
        eligible = [c for c in candidates if c[1] >= floor] or candidates
        best = min(eligible, key=lambda c: (c[0], -c[1]))[2]
        best_err = min(eligible, key=lambda c: (c[0], -c[1]))[0]
        # THE PART MAY BE IN PIECES. Centrelines, extension lines and leaders cross the
        # part, and each one cuts its interior into regions that the tracer returns
        # separately -- none of them the part's shape. MEASURED 2026-09-11 on a customer sheet,
        # a a strip: its interior came back as two 777 x 246 halves and a
        # 1556 x 176 band (aspects 3.2 and 8.8), and the only candidate inside the
        # aspect band was the 2916 x 619 cluster of plate PLUS dimension lines, so every
        # hole was then measured at a scale 1.9x too small. The union of the two halves
        # is 1554 x 249 -- the plate, to a pixel. Adjacent pieces whose union matches
        # the stated proportions better than any single candidate ARE the part.
        merged = _union_of_pieces(rejected_pieces + candidates, expect_aspect, best_err, w, h)
        if (merged is not None and prior_used and prior_bbox is not None
                and _bbox_iou(merged[1].bbox, prior_bbox) < PRIOR_IOU_MIN):
            notes.append("outline_union_off_prior")
            merged = None
        if merged is not None:
            m_err, m_outline, m_area = merged
            best_area = next(area for e, area, o in eligible if o is best)
            # A union wins on MATCH first: one that agrees with the stated proportions
            # better than the best single candidate by a clear margin is the part, and
            # the single was either a piece of it or the plate-plus-dimension-lines
            # cluster (a customer sheet: cluster err 0.23 vs the halves' union 0.02). One that
            # matches EQUALLY -- within the slack -- and is larger is the whole of which
            # the single is a quadrant. One that matches worse is a coincidence of
            # blobs, however large, and the single stands.
            better = m_err < best_err - UNION_ERR_SLACK
            equal_but_larger = abs(m_err - best_err) <= UNION_ERR_SLACK and m_area > best_area
            if better or equal_but_larger:
                best = m_outline
                notes.append("outline_merged_pieces")
        notes.append("expect_aspect=%.3f" % expect_aspect)
    else:
        best = max(candidates, key=lambda c: c[1])[2]
    return best, rejected, notes


def _holes_within(
    outline: PartOutline, circles: list[DetectedCircle], img_w: float, img_h: float
) -> list[HoleInPart]:
    """Keep circles inside the outline bbox and re-express them part-relative."""
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = (x1 - x0), (y1 - y0)
    if bw <= 0 or bh <= 0:
        return []
    inset_x, inset_y = bw * HOLE_INSET_FRAC, bh * HOLE_INSET_FRAC
    short = min(bw, bh)
    out: list[HoleInPart] = []
    for c in circles:
        if not (x0 - inset_x <= c.cx <= x1 + inset_x and y0 - inset_y <= c.cy <= y1 + inset_y):
            continue                       # a callout circle outside the part
        if c.radius >= short * 0.5:
            continue                       # as large as the part — an outline, not a hole
        out.append(
            HoleInPart(
                u=(c.cx - x0) / bw,
                v=(c.cy - y0) / bh,
                radius_frac=c.radius / short,
                page=c.page,
            )
        )
    return out


#: The accumulator ladder the crop pass walks when the production threshold finds
#: fewer holes than the sheet accounts for. Each step admits fainter rings; every ring
#: is still verified for edge support, and a hole is kept only when the drawing's own
#: numbers corroborate it (a chain station under its centre, or a printed φ its size
#: matches). MEASURED 2026-09-11 on 4117-NGN, a clean CAD export: the production
#: threshold found 0 of 8 holes on the page; on the part crop the ladder found 2, 7, 8
#: at 60/40/30, every one within 0.3 mm of the chain stations.
CIRCLE_RELAX_LADDER = tuple(
    float(v) for v in os.environ.get("FACTORY_CIRCLE_RELAX_LADDER", "90,60,40,30").split(",")
    if v.strip()
)
#: How far a CV centre may sit from a chain station and still be "at" it.
STATION_TOL_MM = _frac("FACTORY_CV_STATION_TOL_MM", 1.0)
#: How far a measured diameter may sit from a printed φ and still be that φ.
PRINTED_PHI_REL_TOL = _frac("FACTORY_CV_PRINTED_PHI_TOL", 0.25)
#: The band in which a ring is the countersink or counterbore OF a printed hole rather
#: than a hole of its own: JIS countersinks and counterbores sit at 1.5-2x the through
#: diameter; below 1.15 it is the same size, above 2.2 it is something else.
INNER_RING_RATIO = (
    _frac("FACTORY_CV_INNER_RING_MIN", 1.15),
    _frac("FACTORY_CV_INNER_RING_MAX", 2.2),
)


def _corroborate(
    cx_mm: float, cy_mm: float, d_mm: float,
    stations: tuple[list[float], list[float]] | None,
    printed_mm: list[float] | None,
    ink_stations: tuple[list[float], list[float]] | None = None,
    *,
    require_both_axes: bool = False,
) -> tuple[str, float, float, float]:
    """``(by, cx, cy, d)`` -- what vouches for this hole, and the values snapped to it.

    ``require_both_axes``: on a DENSE level a station on ONE axis is not a voucher. Six
    stations down one axis and none on the other means any ring within a millimetre of
    one of six lines passes, which at fax density is most of them (MEASURED 2026-09-12,
    590-260625-9253-MH: `cv_ink_stations=6/0`, nine phantoms). The one-axis case on a
    dense level is `_admit_station_rows`, which also asks for a vouched partner.

    A station corroborates a CENTRE: the drawing dimensioned that line, so a circle on
    it is where the drawing put something. A printed φ corroborates a SIZE. Either is
    enough; both snap. An empty ``by`` means nothing on the sheet vouches for it.

    Stations come from two readings of the same fact. ``stations`` are the OCR'd chain
    (`25 | 30 | 40 | 30 | 25`); ``ink_stations`` are the ends of the dimension lines the
    ink lane measured on the page, which is the same chain read without any text --
    the reading that survives when OCR returns nothing (4117-NGN, 2026-09-11).
    """
    by = ""
    sx, sy = (stations or ([], []))
    if not (sx or sy) and ink_stations and (ink_stations[0] or ink_stations[1]):
        sx, sy = ink_stations
        station_kind = "ink_station"
    else:
        station_kind = "station"
    if sx and sy:
        nx = min(sx, key=lambda s: abs(s - cx_mm)); ny = min(sy, key=lambda s: abs(s - cy_mm))
        if abs(nx - cx_mm) <= STATION_TOL_MM and abs(ny - cy_mm) <= STATION_TOL_MM:
            by, cx_mm, cy_mm = station_kind, nx, ny
    elif (sx or sy) and not require_both_axes:
        line = sx or sy
        val = cx_mm if sx else cy_mm
        near = min(line, key=lambda s: abs(s - val))
        if abs(near - val) <= STATION_TOL_MM:
            by = station_kind
            if sx:
                cx_mm = near
            else:
                cy_mm = near
    if printed_mm:
        p = min(printed_mm, key=lambda v: abs(v - d_mm))
        if p > 0 and abs(p - d_mm) / p <= PRINTED_PHI_REL_TOL:
            by = by or "printed_phi"
            d_mm = p
        else:
            # THE RING SEEN MAY BE THE COUNTERSINK, NOT THE HOLE. `detect_circles` keeps
            # the OUTER of concentric rings by design (one feature, its outer extent), so
            # a countersunk Φ8.4 measures as its ~Ø13 chamfer. A printed φ smaller than
            # the ring at a countersink/counterbore ratio names the hole that goes
            # through the part -- and the through-hole is the hole. Anything outside
            # that ratio is a different feature and is left at its measured size.
            inner = [v for v in printed_mm
                     if v > 0 and INNER_RING_RATIO[0] <= d_mm / v <= INNER_RING_RATIO[1]]
            if inner:
                by = by or "printed_phi"
                d_mm = max(inner)                        # the nearest ratio to the ring
    return by, cx_mm, cy_mm, d_mm


def _ink_stations_mm(
    image_path: Path, outline: PartOutline, part_mm: tuple[float, float],
) -> tuple[list[float], list[float]]:
    """Chain stations read from the page's INK: the ends of every dimension line.

    A dimension line ends where an extension line drops from the feature it measures,
    so its ends are the same stations the chain's numbers describe -- without reading
    a number. Expressed in part mm, y-up, like the IR.
    """
    try:
        from engineering_parser.ink_dimensions import detect_dimension_lines
    except Exception:  # noqa: BLE001 — optional lane
        return [], []
    try:
        lines, _notes = detect_dimension_lines(image_path)
    except Exception:  # noqa: BLE001 — never let a diagnostic lane fail the reading
        return [], []
    if not lines:
        return [], []
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], []
    ih, iw = img.shape[:2]
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = (x1 - x0), (y1 - y0)
    if bw <= 0 or bh <= 0:
        return [], []
    w_mm, h_mm = float(part_mm[0]), float(part_mm[1])
    xs: list[float] = []
    ys: list[float] = []
    for ln in lines:
        for end in (ln.start, ln.end):
            px, py = end[0] * iw, end[1] * ih
            if ln.axis == "x":
                v = (px - x0) / bw * w_mm
                if 0.0 < v < w_mm:
                    xs.append(round(v, 3))
            else:
                v = (1.0 - (py - y0) / bh) * h_mm
                if 0.0 < v < h_mm:
                    ys.append(round(v, 3))

    def _merge(vals: list[float]) -> list[float]:
        out: list[float] = []
        for v in sorted(vals):
            if not out or abs(v - out[-1]) > STATION_TOL_MM:
                out.append(v)
        return out

    return _merge(xs), _merge(ys)


#: How alike two holes must be in size to vouch for each other by alignment. Holes in
#: a row share a size; the arcs of a slot end, an arrowhead and a countersink's outer
#: ring do not match the through-hole beside them.
ALIGN_SIZE_REL_TOL = _frac("FACTORY_CV_ALIGN_SIZE_TOL", 0.25)


def _same_hole(a, b, tol_u: float, tol_v: float) -> bool:
    """Two detections whose centres sit within either one's radius are one hole --
    the through-hole and the countersink drawn around it, or the same ring found twice
    on neighbouring ladder levels."""
    ra = float(a.radius_frac or 0.0)
    rb = float(b.radius_frac or 0.0)
    reach_u = max(ra, rb, tol_u)
    reach_v = max(ra, rb, tol_v)
    return abs(a.u - b.u) <= reach_u and abs(a.v - b.v) <= reach_v


def _aligned(found: list, tol_u: float, tol_v: float) -> list:
    """Holes that share a centreline with ANOTHER hole: a row or a column.

    On a drawing, holes sit on centrelines the drafter dimensioned, in rows and columns;
    the noise a relaxed detector admits -- an R-arc, a letter, an arrowhead -- does not
    line up with a hole to within a millimetre AND with another such artefact. Alignment
    is therefore evidence from the drawing's own layout, available with no text at all.

    The partner has to be a DIFFERENT hole of about the SAME size. MEASURED 2026-09-11
    on RK01-00-002: a countersink's through-hole and its outer ring, and the same ring
    found on two ladder levels, all "aligned" with each other and shipped as four holes
    where there was one. A single hole cannot be corroborated this way, and is not.
    """
    out = []
    for i, h in enumerate(found):
        dh = float(h.diameter_mm or 0.0)
        for j, g in enumerate(found):
            if j == i or _same_hole(h, g, tol_u, tol_v):
                continue
            dg = float(g.diameter_mm or 0.0)
            if dh > 0 and dg > 0 and abs(dh - dg) / max(dh, dg) > ALIGN_SIZE_REL_TOL:
                continue
            if abs(h.u - g.u) <= tol_u or abs(h.v - g.v) <= tol_v:
                out.append(h)
                break
    return out


#: Rank of what vouched for a hole, for choosing among overlapping detections.
_VOUCH_RANK = {"station": 3, "ink_station": 3, "printed_phi": 2, "aligned": 1, "": 0}


def _merge_overlapping(found: list, tol_u: float, tol_v: float) -> list:
    """One hole per place. Of overlapping detections keep the best-vouched; among
    equals the SMALLER ring -- a countersink's outer ring is drawn around the hole that
    goes through the part, and the through-hole is the hole."""
    kept: list = []
    for h in sorted(found, key=lambda x: (-_VOUCH_RANK.get(x.corroborated_by, 0),
                                         float(x.diameter_mm or 0.0))):
        if any(_same_hole(h, k, tol_u, tol_v) for k in kept):
            continue
        kept.append(h)
    return kept


#: Corroborations that rest on a dimension line the DRAWING drew. `*_row` is the
#: one-axis form admitted by `_admit_station_rows`: a station names one axis, and the
#: other is a line the candidates themselves repeat. Weaker than a two-axis station and
#: far stronger than bare alignment or a size that happens to match, so it ranks with
#: the stations for "may CV replace what the model already placed".
STATION_GRADE: frozenset[str] = frozenset({
    "station", "ink_station", "station_row", "ink_station_row",
})


def _active_stations(
    stations: tuple[list[float], list[float]] | None,
    ink_stations: tuple[list[float], list[float]] | None,
) -> tuple[list[float], list[float], str]:
    """The station lists `_corroborate` would use, and what to call them.

    The same two-reading selection, in one place, so the recovery pass below cannot
    disagree with the pass it is recovering from.
    """
    sx, sy = (stations or ([], []))
    if not (sx or sy) and ink_stations and (ink_stations[0] or ink_stations[1]):
        return list(ink_stations[0]), list(ink_stations[1]), "ink_station"
    return list(sx), list(sy), "station"


def _admit_station_rows(
    found: list[HoleInPart],
    stations: tuple[list[float], list[float]] | None,
    ink_stations: tuple[list[float], list[float]] | None,
    *, w_mm: float, h_mm: float,
) -> int:
    """On a DENSE level, admit a hole a station names on ONE axis when a hole the
    station already vouched for sits on that same line, at the same size.

    WHY THIS IS NOT THE ALIGNMENT RULE. Bare alignment says "something else shares my
    centreline", which at 013-HT's density was true of 292 arrowheads and glyphs. This
    says three things at once: a dimension line the drawing DREW passes through this
    centre on one axis; the partner it lines up with is not another guess but a hole
    that cleared the two-axis station test; and the two measure the same size. Density
    makes the first claim no cheaper -- stations stay fixed and few -- and a junk ring
    would have to fall on a real station AND beside a real hole AND match its diameter.

    MEASURED 2026-09-12 on an a flange. Hough finds all eight of its holes at
    accumulator 40; the level is dense, so both axes were required, and the right-hand
    column sits at x 70.1-70.7 against an ink station at 71.7 -- out by 1.0 to 1.6 mm,
    just past STATION_TOL_MM. Their y landed exactly on the rows the left column had
    already proved. Five of eight shipped, and the three that were dropped were each
    beside an admitted twin of their own diameter.

    The axis the station names is snapped; the axis it does not is left MEASURED, so a
    hole recovered this way never claims more precision than the sheet gave it.
    Returns how many were admitted.
    """
    sx, sy, kind = _active_stations(stations, ink_stations)
    if not (sx and sy):
        return 0                       # one-axis evidence needs two axes to be partial
    # Only TWO-axis stations may vouch for a recovery; a recovered hole cannot be the
    # evidence for the next one, or the rule walks itself across the sheet.
    vouched = [h for h in found if h.corroborated_by in ("station", "ink_station")]
    if not vouched:
        return 0

    # Every candidate the station names on exactly one axis, with that axis snapped.
    partial: list[tuple[HoleInPart, bool, float, float, float]] = []   # h, hit_y, nx, ny, free
    for h in found:
        if h.corroborated_by:
            continue
        d = float(h.diameter_mm or 0.0)
        if d <= 0:
            continue
        cx_mm, cy_mm = h.u * w_mm, (1.0 - h.v) * h_mm
        nx = min(sx, key=lambda s: abs(s - cx_mm))
        ny = min(sy, key=lambda s: abs(s - cy_mm))
        hit_x = abs(nx - cx_mm) <= STATION_TOL_MM
        hit_y = abs(ny - cy_mm) <= STATION_TOL_MM
        if hit_x == hit_y:
            continue                   # both (already corroborated) or neither
        partial.append((h, hit_y, nx, ny, cx_mm if hit_y else cy_mm))

    admitted = 0
    for h, hit_y, nx, ny, free in partial:
        d = float(h.diameter_mm or 0.0)
        cx_mm, cy_mm = h.u * w_mm, (1.0 - h.v) * h_mm
        # (1) a hole the station already vouched for, on the line it named, same size
        if not any(
            (abs((1.0 - v.v) * h_mm - cy_mm) <= STATION_TOL_MM if hit_y
             else abs(v.u * w_mm - cx_mm) <= STATION_TOL_MM)
            and float(v.diameter_mm or 0.0) > 0
            and abs(float(v.diameter_mm) - d) / max(float(v.diameter_mm), d) <= ALIGN_SIZE_REL_TOL
            for v in vouched
        ):
            continue
        # (2) AND the axis the station did NOT name must repeat. Without this a single
        # junk ring anywhere on a column that already holds four real holes is admitted
        # by (1) alone -- MEASURED 2026-09-12 on the flange, a phantom Ø8 at (9.1, 15.6)
        # on the very column whose holes proved the rule. A hole is where TWO lines the
        # drawing supports cross: the station names one, and the other has to be a line,
        # which means at least one further candidate the station names the same way
        # standing at the same free coordinate.
        if not any(
            other is not h and o_hit_y == hit_y and abs(o_free - free) <= STATION_TOL_MM
            for other, o_hit_y, _nx, _ny, o_free in partial
        ):
            continue
        if hit_y:
            h.v = 1.0 - ny / h_mm
        else:
            h.u = nx / w_mm
        h.corroborated_by = kind + "_row"
        admitted += 1
    return admitted


#: How far a measured short axis may sit from the width the sheet STATES and still be
#: believed. Beyond it the region has swallowed something else -- a leader line landing on
#: the hole, a neighbouring dimension -- and the measurement is discarded rather than used.
SLOT_WIDTH_REL_TOL = _frac("FACTORY_CVG_SLOT_WIDTH_TOL", 0.25)
#: Long axis over short axis beyond which a drawn hole is elongated rather than round.
#: A circle measures 1.0 and the tracing noise on these sheets runs to about 1.1.
SLOT_ASPECT_MIN = _frac("FACTORY_CVG_SLOT_ASPECT", 1.25)
#: How far from a feature's centre a piece of its interior may stop and still be part
#: of it, as a fraction of the feature's stated width. A quadrant cut by a centreline
#: stops at the centreline's own edge -- a pixel or two -- and a centre FITTED to an
#: elongated slot sits off its true centre by more (`_snap_to_chain` measured 2.45 mm
#: on a customer sheet). The cell NEXT DOOR is half a feature-width away by construction,
#: because the feature's own boundary lies between them.
#:
#: MEASURED 2026-09-13 on both sheets that have slots, sweeping the value:
#:   0.42 (5.0 mm) -- a customer sheet's third slot collapses to one quadrant, 10 x 11
#:   0.45 .. 0.52  -- both sheets read correctly
#:   0.55 (6.6 mm) -- a customer sheet admits the channel between its extension lines, 23 x 25
#: So the window is bounded on BOTH sides by a real drawing, and this sits in the
#: middle of it. It is also strictly better than the 0.55 it replaces: at 0.55
#: a customer sheet's third slot -- the one with the callout leader landing on it -- read
#: 13 x 15 at 120 degrees, and here it reads 11 x 16 at 90 like its two neighbours.
CENTRE_TOUCH_FRAC = _frac("FACTORY_CV_CENTRE_TOUCH_FRAC", 0.48)


def _enclosed_region(
    image_path: Path | None,
    outline: "PartOutline | None",
    *,
    part_mm: tuple[float, float],
    centre_mm: tuple[float, float],
    width_mm: float,
) -> "tuple[Any, Any, float, float] | None":
    """The pixels the ring at ``centre_mm`` encloses: ``(xs, ys, mm_per_px_x, mm_per_px_y)``.

    Measured from the region the ring ENCLOSES, which is the one part of the drawing a
    centreline cannot corrupt: the dash-dot cross cuts that region into quadrants but
    does not extend it, so the union of the quadrants touching the centre is the ring's
    inside. Contour tracing, flood fill from the centre and ray casting all fail here
    for the same reason -- every hole on these sheets has two centrelines and often a
    leader running through it (MEASURED 2026-09-12, a customer sheet).

    ``width_mm`` is the width the sheet STATES, and it is used twice: to size the
    window, and to size the neighbourhood a quadrant must touch to count. ``None`` when
    nothing is enclosed there.
    """
    if cv2 is None or np is None or image_path is None or outline is None:
        return None
    if width_mm <= 0:
        return None
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = (x1 - x0), (y1 - y0)
    w_mm, h_mm = float(part_mm[0]), float(part_mm[1])
    if bw <= 0 or bh <= 0 or w_mm <= 0 or h_mm <= 0:
        return None
    mmx, mmy = w_mm / bw, h_mm / bh
    ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    # Close the gaps a centreline leaves where it crosses the ring, so the enclosed
    # region really is enclosed and the flood below cannot leak out through them.
    ink = cv2.dilate(ink, np.ones((3, 3), np.uint8), 1)
    win = width_mm * 2.2
    cx = x0 + centre_mm[0] / w_mm * bw
    cy = y0 + (h_mm - centre_mm[1]) / h_mm * bh
    wx, wy = int(win / mmx), int(win / mmy)
    if wx < 3 or wy < 3:
        return None
    sub = ink[max(0, int(cy - wy)):int(cy + wy), max(0, int(cx - wx)):int(cx + wx)]
    if sub.size == 0:
        return None
    h, w = sub.shape
    free = (sub == 0).astype(np.uint8)
    mask = np.zeros((h + 2, w + 2), np.uint8)
    for xx in range(w):                       # every border pixel is outside
        for yy in (0, h - 1):
            if free[yy, xx] == 1:
                cv2.floodFill(free, mask, (xx, yy), 2)
    for yy in range(h):
        for xx in (0, w - 1):
            if free[yy, xx] == 1:
                cv2.floodFill(free, mask, (xx, yy), 2)
    interior = (free == 1).astype(np.uint8)
    n, lab, stats, _cent = cv2.connectedComponentsWithStats(interior, 8)
    # A QUADRANT TOUCHES THE CENTRE. The dash-dot cross cuts the ring's inside into
    # quadrants and every one of them has a CORNER at the centre, so "contains the
    # centre" is what admits them -- allowing for the centreline's own thickness and
    # for a centre that was fitted rather than measured.
    #
    # The old bound was 0.55 x the stated width, which is not that question: it admits
    # any cell whose bbox comes within half a feature-width of the centre, and the
    # drawing next door is full of closed cells. MEASURED 2026-09-13 on
    # 590-260625-9253-MH: the channel between the slot's two `12.0` extension lines is
    # itself a closed cell sitting on the slot's top edge, and its bbox grazed that box
    # by ONE pixel. Unioned in, it made a 24 x 12 obround measure 23 x 25 -- the width
    # then contradicted the sheet, the reading was refused, and the slot shipped as
    # long as it was wide.
    tol = max(3.0, CENTRE_TOUCH_FRAC * width_mm)
    rx, ry = tol / mmx, tol / mmy
    cxp, cyp = w / 2.0, h / 2.0
    sel = np.zeros_like(interior)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < 15:
            continue
        bx, by = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
        bwi, bhi = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        if bx <= cxp + rx and bx + bwi >= cxp - rx and by <= cyp + ry and by + bhi >= cyp - ry:
            sel |= (lab == i).astype(np.uint8)
    ys, xs = np.nonzero(sel)
    if len(xs) == 0:
        return None
    return xs, ys, mmx, mmy


#: Corners are named clockwise from the top-left, the order `measure_corner_radii`
#: returns and the order the emitters walk an outline.
CORNER_NAMES = ("top_left", "top_right", "bottom_right", "bottom_left")
#: Two radii are THE SAME radius within this, relatively. A draughtsman rounds corners
#: to one value; a scan measures each a little differently.
CORNER_AGREE_FRAC = _frac("FACTORY_CVG_CORNER_AGREE", 0.20)
#: Below this a corner is SQUARE: the cut-back is the drawn line, not a fillet. Scaled
#: by the page's own stroke width, because that is exactly what the false signal is.
CORNER_SQUARE_STROKES = _frac("FACTORY_CVG_CORNER_SQUARE_STROKES", 2.5)


def measure_corner_radii(
    image_path: "Path | None",
    outline: "PartOutline | None",
    *,
    part_mm: tuple[float, float],
) -> dict[str, float] | None:
    """The corner radii the drawing DRAWS, keyed by corner, or ``None``.

    Read from the part's INTERIOR, not its edges. A sheet runs its extension and
    dimension lines right along the outline -- on a customer sheet the `50.0` and `40.0` lines sit
    on the plate's own edges -- so walking the edges measures the dimension. Nothing
    outside the part touches its interior. A fillet cuts that interior back from the
    bbox corner, which is how a corner is FOUND; the radius itself is then read by
    fitting a circle to the arc's own boundary points, for the reason `_fit` gives.

    ACCEPTED ONLY IN SYMMETRIC GROUPS, and that is the whole guard. A radius is a
    manufacturing intent applied to a part, so it appears on all four corners or on the
    two that share an edge. Everything else that cuts a corner looks like a radius to
    this measurement and is not one. MEASURED 2026-09-13 across the corpus, as a
    percentage of the part's height, since every threshold here but the final sanity cap
    is relative and the decision does not depend on the part's stated size:

      a customer sheet       9.6  9.6  --   --   top pair agree            -> R4.84 on a 50 mm
                                        plate, against 4.98 from an independent
                                        600 dpi circle fit of the same arc
      4117-NGN     2.6  2.6  2.6  2.6  all four agree            -> rounded, and the
                                        drawing does draw them so
      a customer sheet      --   --   --   +    one corner alone          -> refused
      sketch6536   a    b    b    a    DIAGONAL pairs agree      -> refused: that is a
                                        rotated scan, whose corner cut is a straight
                                        line, and its corners are square on the page
      7098-TN      +    --   --   --   one huge value            -> refused; it is the
                                        plate's diagonal cut, not a fillet
      KS-225       no two agree                                  -> refused

    Two true positives and four true negatives, each checked against the drawing.
    """
    if cv2 is None or np is None or image_path is None or outline is None:
        return None
    w_mm, h_mm = float(part_mm[0]), float(part_mm[1])
    if w_mm <= 0 or h_mm <= 0:
        return None
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = (x1 - x0), (y1 - y0)
    if bw <= 2 or bh <= 2:
        return None
    raw = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    marked = raw > 0
    if not marked.any():
        return None
    stroke_px = 2.0 * float(np.median(cv2.distanceTransform(raw, cv2.DIST_L2, 3)[marked]))
    ink = cv2.dilate(raw, np.ones((3, 3), np.uint8), 1)
    mmx, mmy = w_mm / bw, h_mm / bh
    # The interior, flooded from a point low in the part -- clear of the callouts and
    # leaders that crowd the top of a sheet.
    free = (ink == 0).astype(np.uint8)
    mask = np.zeros((free.shape[0] + 2, free.shape[1] + 2), np.uint8)
    seed = (int(x0 + bw / 2.0), int(y0 + bh * 0.82))
    if not (0 <= seed[1] < free.shape[0] and 0 <= seed[0] < free.shape[1]) or not free[seed[1], seed[0]]:
        return None
    cv2.floodFill(free, mask, seed, 2)
    interior = free == 2
    ys, xs = np.nonzero(interior)
    if len(xs) < 16:
        return None
    ix0, ix1, iy0, iy1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    if (ix1 - ix0) < bw * 0.5 or (iy1 - iy0) < bh * 0.5:
        return None                      # the flood did not reach the part's own corners

    # SQUARE OR NOT is decided in PIXELS, against the page's own stroke. The cut-back
    # and the line width are both lengths on the page, so comparing them needs no
    # millimetres at all -- and converting a DIAGONAL step to mm is exactly where this
    # went wrong before, since one (1 px, 1 px) step covers hypot(mmx, mmy) mm, not
    # half of it.
    square_px = CORNER_SQUARE_STROKES * stroke_px
    limit = int(min(bw, bh) * 0.45)
    # The flooded interior sits inside the drawn line by half its width plus the 3x3
    # dilation, so its arc is that much tighter than the one on the page.
    inset = (stroke_px / 2.0 + 1.0) * max(mmx, mmy)

    def _fit(sx: int, sy: int, cx: int, cy: int, reach: int) -> float | None:
        """The radius of the arc at this corner, by least squares, or ``None``.

        THE DIAGONAL SAYS WHETHER a corner is cut back; it is a poor measure of BY HOW
        MUCH. ``r = d / (sqrt(2) - 1)`` multiplies d by 2.41, so the half-pixel a
        discrete walk always overshoots by becomes a third of a millimetre, and it does
        so in one direction. The arc itself offers ~100 boundary points, and asking all
        of them for one circle is both unbiased and far tighter: on a customer sheet this reads
        4.84 mm where the walk reads 5.35, against 4.98 from an independent fit of the
        same arc at 600 dpi. Synthetic plates drawn with 3, 6 and 10 mm fillets, at
        three line weights, read back within a third of a millimetre either way.
        """
        pts = []
        for i in range(reach):
            y = cy + sy * i
            if not (0 <= y < interior.shape[0]):
                break
            row = interior[y, min(cx, cx + sx * reach):max(cx, cx + sx * reach) + 1]
            on = np.nonzero(row)[0]
            if not len(on):
                continue
            off = int(on[0]) if sx > 0 else int(len(row) - 1 - on[-1])
            if 1 <= off < reach - 1:       # neither the straight edge nor beyond the arc
                pts.append((cx + sx * off, y))
        if len(pts) < 8:
            return None
        a = np.array(pts, float)
        m = np.c_[2 * a[:, 0], 2 * a[:, 1], np.ones(len(a))]
        try:
            fx, fy, c = np.linalg.lstsq(m, (a ** 2).sum(axis=1), rcond=None)[0]
        except np.linalg.LinAlgError:
            return None
        r_px = math.sqrt(max(0.0, c + fx * fx + fy * fy))
        # THE CENTRE OF A FILLET STANDS ONE RADIUS OFF EACH EDGE IT TOUCHES -- that is
        # what makes it a fillet rather than any old arc, and it is the only check the
        # fit needs. A small residual proves nothing here: a 45-degree CHAMFER is very
        # nearly collinear, so it fits a huge circle to within a third of a pixel.
        # What gives it away is where that circle's centre lands.
        if abs(abs(fx - cx) - r_px) > r_px * 0.35 or abs(abs(fy - cy) - r_px) > r_px * 0.35:
            return None
        return r_px * max(mmx, mmy) + inset

    radii: list[float | None] = []
    for sx, sy, cx, cy in ((+1, +1, ix0, iy0), (-1, +1, ix1, iy0),
                           (-1, -1, ix1, iy1), (+1, -1, ix0, iy1)):
        hit = None
        for k in range(limit):
            px, py = cx + sx * k, cy + sy * k
            if not (0 <= py < interior.shape[0] and 0 <= px < interior.shape[1]):
                break
            if interior[py, px]:
                hit = k
                break
        if hit is None:
            radii.append(None)
            continue
        if hit * math.sqrt(2.0) <= square_px:
            radii.append(0.0)             # the cut-back IS the drawn line
            continue
        # No second opinion when the fit declines. `r = d / (sqrt(2) - 1)` off the
        # diagonal is available and wrong by a third of a millimetre in one direction,
        # and a corner this reader cannot measure is one it should not report.
        radii.append(_fit(sx, sy, cx, cy, max(8, int(hit * 3.0))))
    if any(r is None for r in radii):
        return None
    rounded = [i for i, r in enumerate(radii) if r and r > 0]
    if not rounded:
        return None

    def agree(idx: list[int]) -> bool:
        vals = [radii[i] for i in idx]
        return max(vals) - min(vals) <= CORNER_AGREE_FRAC * max(vals)

    # All four, or the two that share an EDGE with the other two square. Diagonal pairs
    # are deliberately not a group: that is what a rotated scan produces.
    groups = (
        [0, 1, 2, 3],
        [0, 1], [2, 3],                          # the top edge, the bottom edge
        [0, 3], [1, 2],                          # the left edge, the right edge
    )
    for idx in groups:
        if sorted(rounded) != sorted(idx) or not agree(idx):
            continue
        value = sum(radii[i] for i in idx) / len(idx)
        if value <= 0 or value >= min(w_mm, h_mm) / 2.0:
            return None
        return {CORNER_NAMES[i]: round(value, 2) for i in idx}
    return None


def measure_drawn_extent(
    image_path: Path | None,
    outline: "PartOutline | None",
    *,
    part_mm: tuple[float, float],
    centre_mm: tuple[float, float],
    width_mm: float,
) -> tuple[float, float] | None:
    """The drawn size of the feature at ``centre_mm``, as ``(width, height)`` in mm.

    Axis-aligned, which is all a caller needs when it only wants to know how big the
    thing is. `measure_drawn_oriented` asks the same region which WAY it runs.
    """
    got = _enclosed_region(
        image_path, outline, part_mm=part_mm, centre_mm=centre_mm, width_mm=width_mm
    )
    if got is None:
        return None
    xs, ys, mmx, mmy = got
    return ((xs.max() - xs.min() + 1) * mmx, (ys.max() - ys.min() + 1) * mmy)


def measure_drawn_oriented(
    image_path: Path | None,
    outline: "PartOutline | None",
    *,
    part_mm: tuple[float, float],
    centre_mm: tuple[float, float],
    width_mm: float,
) -> tuple[float, float, float] | None:
    """``(short, long, angle)`` in mm and degrees -- the region as it is actually drawn.

    A slot runs the way the draughtsman drew it. Deciding only whether it is taller than
    it is wide can say 0 or 90 and nothing else, so a slot at any other angle is modelled
    across the wrong axis and cut in the wrong place. The smallest rectangle that
    contains the enclosed region carries both its size and its direction, so the same
    measurement answers both.

    ``angle`` is the direction of the LONG axis, degrees counter-clockwise from +X in
    the PART's frame -- y up, the frame the emitters rotate in. Image rows grow
    downward, so the points are flipped before the rectangle is fitted; measuring the
    angle in image space would mirror every slot that is not square to the page.

    Taken modulo 180: a slot has no head or tail, so 200 degrees is 20 degrees.
    """
    if cv2 is None or np is None:
        return None
    got = _enclosed_region(
        image_path, outline, part_mm=part_mm, centre_mm=centre_mm, width_mm=width_mm
    )
    if got is None:
        return None
    xs, ys, mmx, mmy = got
    pts = np.column_stack((
        xs.astype(np.float32) * float(mmx),
        -ys.astype(np.float32) * float(mmy),
    ))
    if len(pts) < 3:
        return None
    (_cx, _cy), (rw, rh), _a = cv2.minAreaRect(pts)
    if rw <= 0 or rh <= 0:
        return None
    # The longest EDGE of that rectangle, rather than OpenCV's angle convention, which
    # has changed between releases and is reported against whichever side it calls the
    # width. An edge cannot be ambiguous.
    box = cv2.boxPoints(((_cx, _cy), (rw, rh), _a))
    p = q = None
    longest = -1.0
    for i in range(4):
        a, b = box[i], box[(i + 1) % 4]
        d = float(np.hypot(b[0] - a[0], b[1] - a[1]))
        if d > longest:
            longest, p, q = d, a, b
    angle = float(np.degrees(np.arctan2(q[1] - p[1], q[0] - p[0]))) % 180.0
    return float(min(rw, rh)), float(max(rw, rh)), angle


def _snap_to_chain(
    holes: list[HoleInPart],
    stations: tuple[list[float], list[float]] | None,
    *, w_mm: float, h_mm: float,
) -> int:
    """Put admitted holes ON the grid the sheet's own dimension chain states.

    A station corroborates a centre within STATION_TOL_MM, and that tolerance is about
    ADMISSION -- is this ring a hole the drawing put there. Once a hole is admitted the
    question is different: the sheet says where its holes are, a printed chain outranks a
    measured centre (ocr_callout 5 against cv 4), so the hole belongs on the chain even
    when its ring was fitted a couple of millimetres off.

    MEASURED 2026-09-12 on a customer sheet as uploaded from the UI. Its chain states
    `10 | 143 | 143 | 10` across and `16 | 24 | 10` down, so the six holes sit on
    x 10/153/296 by y 16/40. Three were admitted by SIZE (`printed_phi`, a Ø12 match) and
    kept their measured centres: (297.6, 13.55), (151.3, 13.96), (153.1, 41.06) -- out by
    up to 2.45 mm, because three of the six are `長穴` slots and a ring fitted to an
    elongated slot sits off its true centre.

    TEXT CHAINS ONLY, and that is the whole guard. `stations_from_text` returns a chain
    only when it SUMS to the overall, so every station on that axis is known and a hole
    must be on one of them. Ink stations are the ends of whatever dimension lines were
    found -- partial by nature -- and snapping to those would move a hole onto a
    neighbour's line: on the flange the ink lane found one x station at 71.7 for a part
    that truly has columns at 71 and 70.05, and snapping would have put its M5s on the
    M8 column. Nothing snaps to a station it is not nearer to than any other, either.
    """
    if not stations:
        return 0
    moved = 0
    for axis, line, span in (("u", stations[0], w_mm), ("v", stations[1], h_mm)):
        if not line or span <= 0:
            continue
        ordered = sorted(line)
        for hole in holes:
            if not hole.corroborated_by:
                continue
            value = hole.u * w_mm if axis == "u" else (1.0 - hole.v) * h_mm
            nearest = min(ordered, key=lambda s: abs(s - value))
            # EQUIDISTANT MEANS THE CHAIN DOES NOT SAY. A centre exactly between two
            # stations belongs to neither, and `min` would hand it to whichever sorts
            # first -- decided, in a measured case, by floating-point noise a few parts
            # in 10^15 wide. Ties are left where they were measured.
            ranked = sorted(abs(s - value) for s in ordered)
            if len(ranked) > 1 and (ranked[1] - ranked[0]) <= 1e-6:
                continue
            others = [s for s in ordered if s != nearest]
            # TWO BOUNDS, and the second is the one that matters. Half the distance to
            # the next station keeps a hole from ever crossing to a station it is not
            # already nearest to (a hole exactly midway does not move at all). But on
            # this part that half-gap is 71.5 mm, which would drag a ring 53 mm across
            # the plate onto a station -- so the move is also capped at the hole's own
            # SIZE: a centre within a diameter of a stated station is that station's
            # hole, and one further off is a different feature or a misdetection, and
            # either way not something to relocate quietly.
            gap = min((abs(s - nearest) for s in others), default=span)
            bound = min(gap / 2.0, max(float(hole.diameter_mm or 0.0), STATION_TOL_MM))
            if abs(nearest - value) >= bound:
                continue
            if abs(nearest - value) <= 1e-9:
                continue
            if axis == "u":
                hole.u = nearest / w_mm
            else:
                hole.v = 1.0 - nearest / h_mm
            moved += 1
    return moved


def _relax_on_crop(
    image_path: Path, outline: PartOutline, img_w: float, img_h: float, *,
    part_mm: tuple[float, float], expected_holes: int | None,
    stations: tuple[list[float], list[float]] | None, printed_mm: list[float] | None,
    page: int,
) -> tuple[list[HoleInPart], list[str]]:
    """Holes on the part crop, admitted only as far as the sheet's evidence reaches."""
    import tempfile

    notes: list[str] = []
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = (x1 - x0), (y1 - y0)
    if bw <= 0 or bh <= 0:
        return [], ["cv_relax_skipped:degenerate_outline"]
    w_mm, h_mm = float(part_mm[0]), float(part_mm[1])
    mm_per_px = (w_mm / bw + h_mm / bh) / 2.0
    # THE LADDER IS A SEARCH FOR HOLES THE SHEET SAYS EXIST. Relaxing the detector
    # until rings appear is justified by a callout the strict levels failed to find --
    # the a flange's `4-M8` at accumulator 40. A sheet that states no hole at all
    # -- no φ, no `n-`, no chain -- has given the ladder nothing to look for, and what
    # it finds at accumulator 30 on a fax is arrowheads and glyphs. MEASURED 2026-09-12
    # on 590-260625-9253-MH: `cv_raw_circle_count=0`, no hole callout anywhere, and the
    # ladder still shipped nine "holes" of 2 to 8 mm into a a plate whose only
    # feature is a slot.
    if not expected_holes and not printed_mm and not (stations and (stations[0] or stations[1])):
        return [], ["cv_relax_skipped:no_stated_holes"]
    # The drawing's own dimension lines, when the text gave no chain to check against.
    ink_stations: tuple[list[float], list[float]] | None = None
    if not (stations and (stations[0] or stations[1])):
        ink_stations = _ink_stations_mm(image_path, outline, part_mm)
        if ink_stations[0] or ink_stations[1]:
            notes.append("cv_ink_stations=%d/%d" % (len(ink_stations[0]), len(ink_stations[1])))
    pad = int(max(4, 0.02 * min(bw, bh)))
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], ["cv_relax_skipped:unreadable"]
    cx0, cy0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
    crop = img[cy0:int(y1) + pad, cx0:int(x1) + pad]
    best: list[HoleInPart] = []
    best_acc = None
    # HOW MANY HOLES A PART CAN HAVE, from the pipeline's own feature budget. A ladder
    # level whose ring-verified candidates exceed it is DENSE: the detector is reading
    # arrowheads, glyphs and arcs as rings, and at that density "shares a centreline
    # with another candidate" is true of everything -- MEASURED 2026-09-11 on 013-HT,
    # where alignment alone admitted 292 "holes". On a dense level only a station or a
    # printed φ may vouch (evidence independent of the density), and the ladder stops
    # there: relaxing further only gets denser. A level that still yields more
    # corroborated holes than the budget is rejected outright.
    try:
        from factory_kernel.feature_cap import max_features_default
        budget = int(max_features_default())
    except Exception:  # noqa: BLE001 — the kernel is always importable in the product
        budget = 20
    with tempfile.TemporaryDirectory() as td:
        cp = Path(td) / "part.png"
        cv2.imwrite(str(cp), crop)
        for acc in CIRCLE_RELAX_LADDER:
            res = detect_circles(cp, page=page, accumulator_threshold=acc)
            if not res.available:
                break
            in_part = [c for c in res.circles
                       if x0 <= c.cx + cx0 <= x1 and y0 <= c.cy + cy0 <= y1
                       and c.radius < min(bw, bh) * 0.5]
            dense = len(in_part) > max(budget, expected_holes or 0)
            if dense:
                notes.append("cv_relax_dense_level=%g:%d" % (acc, len(in_part)))
            found: list[HoleInPart] = []
            for c in res.circles:
                px, py = c.cx + cx0, c.cy + cy0            # back to page pixels
                if not (x0 <= px <= x1 and y0 <= py <= y1):
                    continue
                if c.radius >= min(bw, bh) * 0.5:
                    continue
                cx_mm = (px - x0) / bw * w_mm
                cy_mm = (1.0 - (py - y0) / bh) * h_mm      # y-up, like the IR
                d_mm = 2.0 * c.radius * mm_per_px
                by, sx_mm, sy_mm, sd_mm = _corroborate(
                    cx_mm, cy_mm, d_mm, stations, printed_mm, ink_stations,
                    require_both_axes=dense,
                )
                # ON A DENSE LEVEL, SIZE IS NOT EVIDENCE. Eighty-five ring-verified
                # candidates on one crop include many whose diameter falls within 25 %
                # of any printed φ by chance -- MEASURED 2026-09-11 on a customer sheet, where
                # seven "Ø12 holes" were admitted by size alone at positions on no
                # station. Density undermines size-match exactly as it undermines
                # alignment; a station is fixed and few, and does not.
                if dense and by == "printed_phi":
                    by = ""
                # Not yet vouched for: carried forward for the alignment pass below,
                # marked so it is admitted only if a row or column claims it.
                found.append(HoleInPart(
                    u=sx_mm / w_mm, v=1.0 - sy_mm / h_mm,
                    radius_frac=(sd_mm / 2.0) / (min(w_mm, h_mm)),
                    page=page, diameter_mm=round(sd_mm, 2), corroborated_by=by,
                ))
            # Alignment: a hole in a row or column with another is corroborated by the
            # drawing's own layout. Judged over every ring-verified circle of this pass,
            # so an aligned pair vouches for each other; then only the vouched survive.
            tol_u, tol_v = STATION_TOL_MM / w_mm, STATION_TOL_MM / h_mm
            # Overlapping rings are one hole BEFORE alignment is judged, so a hole's
            # own countersink cannot be its alignment partner.
            found = _merge_overlapping(found, tol_u, tol_v)
            if not dense:
                aligned_ids = {id(h) for h in _aligned(found, tol_u, tol_v)}
                for h in found:
                    if not h.corroborated_by and id(h) in aligned_ids:
                        h.corroborated_by = "aligned"
            else:
                # Dense: alignment alone is worthless, but a station on one axis plus an
                # already-vouched twin of the same size on that line is not alone.
                n = _admit_station_rows(found, stations, ink_stations, w_mm=w_mm, h_mm=h_mm)
                if n:
                    notes.append("cv_station_row_admitted=%d" % n)
            found = [h for h in found if h.corroborated_by]
            found = _merge_overlapping(found, tol_u, tol_v)
            if len(found) > max(budget, expected_holes or 0):
                notes.append("cv_relax_level_rejected=%g:%d" % (acc, len(found)))
                found = []
            if len(found) > len(best):
                best, best_acc = found, acc
            if dense:
                break                                   # further relaxation only gets denser
            if expected_holes and len(best) >= expected_holes:
                break
    if best:
        snapped = _snap_to_chain(best, stations, w_mm=w_mm, h_mm=h_mm)
        if snapped:
            notes.append("cv_snapped_to_chain=%d" % snapped)
        notes.append("cv_relaxed_accumulator=%g" % best_acc)
        notes.append("cv_corroborated=%d" % len(best))
        notes.append("cv_corroborated_by=" + ",".join(sorted({h.corroborated_by for h in best})))
    else:
        notes.append("cv_relax_found_nothing_corroborated")
    return best, notes


def extract_cv_geometry(
    image_path: Path | None,
    *,
    page: int = 1,
    circle_accumulator: float | None = None,
    expect_aspect: float | None = None,
    part_mm: tuple[float, float] | None = None,
    expected_holes: int | None = None,
    stations: tuple[list[float], list[float]] | None = None,
    printed_mm: list[float] | None = None,
    prior_bbox: tuple[float, float, float, float] | None = None,
) -> CVGeometry:
    """Recover part outline + in-part holes from one raster page.

    ``circle_accumulator`` overrides the Hough sensitivity for this call only;
    ``None`` uses ``circles.ACCUMULATOR_THRESHOLD``, the value measured at 92 %
    recall on real ParaCAD drawings. It is exposed because that default is
    calibrated to the heavy ink of real scans and finds nothing on thin-line
    synthetic renders — so tests can be deterministic without weakening the
    production setting.

    !!! Known limitation
        Small-hole recall at the production threshold is unvalidated against
        labelled real data. Tune it only against golden geometry (F-014/F-020),
        never against synthetic fixtures.

    Fail-open by construction: any missing dependency, unreadable image or absent
    outline yields ``available``/``outline`` falsy and the caller proceeds exactly
    as it does today.
    """
    if not ENABLED:
        return CVGeometry(available=False, notes=["disabled"])
    if cv2 is None or np is None:
        return CVGeometry(available=False, notes=["cv_unavailable"])

    outline, rejected, notes = detect_part_outline(
        image_path, expect_aspect=expect_aspect, prior_bbox=prior_bbox
    )
    if outline is None:
        return CVGeometry(available=True, outline=None, rejected_contours=rejected, notes=notes)

    circle_res = detect_circles(image_path, page=page, accumulator_threshold=circle_accumulator)
    holes: list[HoleInPart] = []
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    img_h, img_w = (img.shape[:2] if img is not None else (0, 0))
    if circle_res.available and circle_res.circles and img is not None:
        holes = _holes_within(outline, circle_res.circles, float(img_w), float(img_h))

    # THE PRODUCTION THRESHOLD IS TUNED TO HEAVY SCAN INK, and on a thin-line CAD
    # export it finds nothing. When the caller knows the part's size and the sheet
    # offers something to check a hole against, look again on the part crop -- but
    # admit only what the sheet vouches for. Never on a page nothing corroborates.
    # Always, once the part's size is known and no caller pinned the threshold: the
    # sources that vouch for a hole (chain stations, printed φ, the dimension lines'
    # own ends, a row or column of other holes) are all checked inside, and a page
    # that offers none of them admits nothing.
    if (img is not None and part_mm and circle_accumulator is None
            and (expected_holes is None or len(holes) < expected_holes)):
        relaxed, rnotes = _relax_on_crop(
            image_path, outline, float(img_w), float(img_h), part_mm=part_mm,
            expected_holes=expected_holes, stations=stations, printed_mm=printed_mm,
            page=page,
        )
        notes = list(notes) + rnotes
        if len(relaxed) > len(holes):
            holes = relaxed

    return CVGeometry(
        available=True,
        outline=outline,
        holes=holes,
        raw_circle_count=circle_res.count if circle_res.available else 0,
        rejected_contours=rejected,
        notes=notes,
    )


def resolve_scale(
    outline: PartOutline,
    *,
    width_mm: float | None = None,
    height_mm: float | None = None,
) -> tuple[float, float] | None:
    """Map the outline to millimetres using a caller-supplied reference.

    Returns ``(width_mm, height_mm)`` for the part's bounding box, or **``None``
    when no mm reference is available** — this module never guesses a dimension.
    A ``None`` here is what turns into an honest "confirm one dimension" clarify
    instead of fabricated geometry, which is the whole point of the TRUST split:
    CV supplies the shape, OCR or the operator supplies the size.

    Given only one of the two, the missing one is derived from the *measured pixel
    aspect ratio* — that is a shape property CV legitimately owns, not an invented
    number.
    """
    pw, ph = outline.px_width, outline.px_height
    if pw <= 0 or ph <= 0:
        return None
    if width_mm and height_mm:
        return float(width_mm), float(height_mm)
    if width_mm:
        return float(width_mm), float(width_mm) * (ph / pw)
    if height_mm:
        return float(height_mm) * (pw / ph), float(height_mm)
    return None
