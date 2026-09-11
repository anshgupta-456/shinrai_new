"""Finding the VIEWS on a sheet before reading anything in them — §5.1/§5.2.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE RESOLUTION ARGUMENT, again, one level up from ``callout_ocr``. A drawing is not one
picture; it is three or four pictures and a title block sharing a page. Running the VLM
and the parser on the whole sheet spends the model's resolution budget on white space
and dimension rails, and invites the confusion that produces the wrong part: a diameter
from the side view attached to the outline of the front view. Crop each view and both
problems shrink at once — more pixels per view, and no way to mix two of them up.

WHAT THIS OWNS AND DOES NOT. It finds RECTANGLES and their spatial relationships. It
never reads a number, never names a feature, and never decides what a view means; that
stays with OCR and the extractor, as the TRUST law requires (``geometry_cv``'s header
states the same division for outlines). Coordinates are normalised [0,1] so a 960 px
sketch and a 3000 px scan behave identically.

ON NAMING THE VIEWS. This labels by RELATIVE POSITION — the primary view, the ones
sharing its horizontal band, the ones sharing its vertical band — and deliberately does
not claim which is "top" and which is "bottom". First-angle projection (JIS, ISO) and
third-angle (ASME) put them on OPPOSITE sides, the sheet does not always say which is in
use, and guessing wrong swaps two views. The fusion in ``view_fusion`` does not need the
answer: what it needs is that a view SHARES AN AXIS with the primary, which is exactly
what position gives without a convention.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Mirrors ``geometry_cv.CV_IMPORT_ERROR`` — the absence is recorded, not just tolerated.
CV_IMPORT_ERROR = ""

try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover — additive; callers keep their behaviour
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


ENABLED = os.environ.get("FACTORY_VIEW_SEGMENT", "1") == "1"

#: A view smaller than this fraction of the page is a dimension rail, a note, or noise.
MIN_VIEW_AREA = _frac("FACTORY_VIEW_MIN_AREA", 0.01)
#: A box larger than this is the page frame, not a view.
MAX_VIEW_AREA = _frac("FACTORY_VIEW_MAX_AREA", 0.85)
#: Ink blobs closer than this fraction of the page's short side belong to one view.
#: This is the knob that decides whether a dimension line joins its view or floats: too
#: small and every leader is its own "view", too large and the whole sheet becomes one.
CLUSTER_GAP = _frac("FACTORY_VIEW_CLUSTER_GAP", 0.035)
#: Two views share an axis when their spans overlap by at least this fraction.
AXIS_OVERLAP = _frac("FACTORY_VIEW_AXIS_OVERLAP", 0.35)

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 — normalised


@dataclass(frozen=True)
class ViewRegion:
    """One view found on the sheet."""

    id: str
    bbox: Box
    role: str            # primary | horizontal | vertical | detached
    area: float

    def as_source_view(self, page: int = 1) -> dict[str, Any]:
        """The ``SourceView`` shape the IR carries.

        ``kind`` stays ``unknown`` for anything but the primary view, on purpose: see
        the module docstring on first- vs third-angle. Position is recorded in ``bbox``
        and role, which is what the solver actually consumes.
        """
        return {
            "id": self.id,
            "kind": "front" if self.role == "primary" else "unknown",
            "page": page,
            "bbox": list(self.bbox),
            "entity_ids": [],
        }


# ── pure geometry (no OpenCV) ───────────────────────────────────────────────


def box_area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def boxes_touch(a: Box, b: Box, gap: float) -> bool:
    """Whether two boxes are within ``gap`` of each other (or overlap)."""
    return not (
        a[2] + gap < b[0] or b[2] + gap < a[0] or a[3] + gap < b[1] or b[3] + gap < a[1]
    )


def union_box(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def cluster_boxes(boxes: list[Box], *, gap: float = CLUSTER_GAP) -> list[Box]:
    """Merge boxes that are within ``gap`` of one another, transitively.

    Iterated to a fixed point rather than done in one pass: merging A with B can bring
    the union within reach of C, and a single pass would leave a view split in two
    depending only on the order the contours came back in.
    """
    merged = list(boxes)
    changed = True
    while changed:
        changed = False
        out: list[Box] = []
        for box in merged:
            for i, kept in enumerate(out):
                if boxes_touch(box, kept, gap):
                    out[i] = union_box(kept, box)
                    changed = True
                    break
            else:
                out.append(box)
        merged = out
    return merged


def drop_frame_and_noise(
    boxes: list[Box], *, min_area: float = MIN_VIEW_AREA, max_area: float = MAX_VIEW_AREA
) -> list[Box]:
    """Reject the page frame (too large) and rails/noise (too small)."""
    return [b for b in boxes if min_area <= box_area(b) <= max_area]


def drop_overlapping(boxes: list[Box], excluded: list[Box], *, min_overlap: float = 0.5) -> list[Box]:
    """Drop boxes that sit mostly inside an excluded region (e.g. the title block)."""
    out: list[Box] = []
    for box in boxes:
        area = box_area(box)
        if area <= 0:
            continue
        covered = sum(box_area(_intersect(box, ex)) for ex in excluded)
        if area > 0 and covered / area >= min_overlap:
            continue
        out.append(box)
    return out


def _intersect(a: Box, b: Box) -> Box:
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def _span_overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    """Overlap of two 1-D spans as a fraction of the SHORTER one."""
    inter = min(a1, b1) - max(a0, b0)
    shorter = min(a1 - a0, b1 - b0)
    if shorter <= 0:
        return 0.0
    return max(0.0, inter) / shorter


def label_views(boxes: list[Box], *, axis_overlap: float = AXIS_OVERLAP) -> list[ViewRegion]:
    """Assign roles by position relative to the largest view.

    The largest view is the primary — on an engineering sheet the view carrying the
    profile is the one drawn biggest, and unlike a projection convention that is not a
    regional standard we have to guess at.

    A view sharing the primary's ROWS carries its depth along X; one sharing its COLUMNS
    carries depth along Y. That is the relationship ``view_fusion`` consumes. Anything
    aligned with neither is ``detached`` — a detail or an isometric — and is carried
    rather than guessed at.
    """
    if not boxes:
        return []
    ordered = sorted(boxes, key=box_area, reverse=True)
    primary = ordered[0]
    regions = [ViewRegion(id="v1", bbox=primary, role="primary", area=box_area(primary))]
    for i, box in enumerate(ordered[1:], start=2):
        rows = _span_overlap(box[1], box[3], primary[1], primary[3])
        cols = _span_overlap(box[0], box[2], primary[0], primary[2])
        if rows >= axis_overlap and rows >= cols:
            role = "horizontal"
        elif cols >= axis_overlap:
            role = "vertical"
        else:
            role = "detached"
        regions.append(ViewRegion(id=f"v{i}", bbox=box, role=role, area=box_area(box)))
    return regions


def crop_box_pixels(bbox: Box, width: int, height: int, *, pad: float = 0.01) -> tuple[int, int, int, int]:
    """A normalised view box → integer pixel crop, padded and clamped to the page."""
    x0 = max(0, int((bbox[0] - pad) * width))
    y0 = max(0, int((bbox[1] - pad) * height))
    x1 = min(width, int((bbox[2] + pad) * width) + 1)
    y1 = min(height, int((bbox[3] + pad) * height) + 1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return 0, 0, width, height
    return x0, y0, x1, y1


# ── the CV pass ─────────────────────────────────────────────────────────────


def segment_views(
    image_path: Path | None,
    *,
    excluded: list[Box] | None = None,
) -> tuple[list[ViewRegion], list[str]]:
    """Ink-region clustering → view boxes. Returns ``(regions, notes)``.

    Degrades exactly like ``geometry_cv``: no OpenCV, no file, or no ink → an empty list
    and a note, and the caller keeps whole-sheet behaviour. Never raises, because a page
    whose views cannot be separated is a page to read whole, not a job to fail.
    """
    notes: list[str] = []
    if not ENABLED:
        return [], ["view_segment_disabled"]
    if cv2 is None or np is None:
        return [], [f"cv_unavailable:{CV_IMPORT_ERROR}"]
    if image_path is None or not Path(image_path).is_file():
        return [], ["no_image"]

    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [], ["unreadable_image"]
    height, width = img.shape[:2]
    if height < 8 or width < 8:
        return [], ["image_too_small"]

    blurred = cv2.GaussianBlur(img, (3, 3), 0)
    _, ink = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    # Dilate so the strokes of one view join up before they are clustered. The kernel is
    # a fraction of the short side for the same reason every threshold here is: a 960 px
    # sketch and a 3000 px scan must behave identically.
    short = min(height, width)
    k = max(3, int(short * CLUSTER_GAP))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    joined = cv2.dilate(ink, kernel, iterations=1)

    contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    raw: list[Box] = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        raw.append((x / width, y / height, (x + w) / width, (y + h) / height))
    if not raw:
        return [], ["no_ink"]

    boxes = cluster_boxes(raw)
    boxes = drop_frame_and_noise(boxes)
    if excluded:
        boxes = drop_overlapping(boxes, excluded)
    if not boxes:
        notes.append("no_view_survived_filters")
        return [], notes

    regions = label_views(boxes)
    notes.append(f"views={len(regions)}")
    return regions, notes


# ── §5.4 section views: the hatch is what says "this is a cut" ──────────────


@dataclass(frozen=True)
class HatchResult:
    """Whether a view region carries section hatching, and what it looks like."""

    is_section: bool
    angle_deg: float
    line_count: int
    spacing: float          # median gap between adjacent hatch lines, in pixels
    notes: tuple[str, ...] = ()


#: A hatch is a bundle of parallel lines at one angle. Fewer than this and a pair of
#: dimension leaders that happen to be parallel would read as a section.
MIN_HATCH_LINES = int(os.environ.get("FACTORY_HATCH_MIN_LINES", "6"))
#: How close to one another the angles must be to count as one bundle.
HATCH_ANGLE_TOL_DEG = _frac("FACTORY_HATCH_ANGLE_TOL", 6.0)
#: Hatching is EVENLY spaced; that is what separates it from a bundle of parallel
#: geometry lines, which is the false positive that matters. Expressed as the allowed
#: spread of the gaps relative to their median.
HATCH_SPACING_TOL = _frac("FACTORY_HATCH_SPACING_TOL", 0.45)


def dominant_angle(angles: list[float], *, tol_deg: float = HATCH_ANGLE_TOL_DEG) -> tuple[float, list[int]]:
    """The angle with the most lines near it, and their indices.

    Angles are treated modulo 180°: a hatch line has no direction, and letting 44° and
    224° fall in different bundles would halve every count.
    """
    if not angles:
        return 0.0, []
    best_angle = 0.0
    best: list[int] = []
    for centre in angles:
        members = [
            i for i, a in enumerate(angles)
            if _angle_distance(a, centre) <= tol_deg
        ]
        if len(members) > len(best):
            best_angle, best = centre, members
    return best_angle % 180.0, best


def _angle_distance(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def looks_like_hatching(
    offsets: list[float],
    *,
    min_lines: int = MIN_HATCH_LINES,
    spacing_tol: float = HATCH_SPACING_TOL,
) -> tuple[bool, float]:
    """Whether perpendicular offsets of a parallel bundle are EVENLY spaced.

    Returns ``(is_hatching, median_spacing)``. Even spacing is the discriminator that
    matters: a section's hatch is drawn at a fixed pitch, while a bundle of parallel
    GEOMETRY lines (a stack of shaft steps, a row of ribs) is spaced by the part. Using
    line count alone marks every stepped shaft as a section, which would send its
    internal depths to the wrong reader.
    """
    if len(offsets) < min_lines:
        return False, 0.0
    ordered = _collapse_stroke_edges(sorted(offsets))
    if len(ordered) < min_lines:
        return False, 0.0
    gaps = [b - a for a, b in zip(ordered, ordered[1:]) if b - a > 1e-6]
    if len(gaps) < min_lines - 1:
        return False, 0.0
    ranked = sorted(gaps)
    median = ranked[len(ranked) // 2]
    if median <= 0:
        return False, 0.0
    spread = max(abs(g - median) / median for g in gaps)
    return spread <= spacing_tol, median


def _collapse_stroke_edges(ordered: list[float]) -> list[float]:
    """Fold the two edges of one drawn stroke into one line.

    Canny reports BOTH sides of every stroke, so a hatch drawn at a 7 px pitch comes
    back as offsets spaced 1.4, 5.6, 1.4, 5.6 … — perfectly even hatching that fails an
    evenness test, because the test is then measuring stroke width half the time. This
    was found by drawing a synthetic 45° hatch and watching it be rejected.

    The large gaps (90th percentile) are the ones BETWEEN strokes, so they set the
    scale; the median cannot, because with doubled edges it sits between the two
    populations. Half of that scale separates them: for a stroke of width w at pitch P
    the two gap populations are w and P-w, and the split works whenever w < P/3 — which
    is every hatch anyone draws, since one thicker than that would read as solid fill.

    Measured on the synthetic 45° fixture: gaps come back as 2.83 and 7.07 px, so the
    threshold lands at 3.5 and the two edges of each stroke fold into one line at the
    true 9.9 px perpendicular pitch.
    """
    if len(ordered) < 3:
        return ordered
    gaps = sorted(b - a for a, b in zip(ordered, ordered[1:]))
    scale = gaps[min(len(gaps) - 1, int(len(gaps) * 0.9))]
    threshold = max(1e-9, scale * 0.5)
    out = [ordered[0]]
    for value in ordered[1:]:
        if value - out[-1] > threshold:
            out.append(value)
    return out


def detect_hatching(image_path: Path | None, bbox: Box | None = None) -> HatchResult:
    """Look for section hatching inside ``bbox`` (the whole page when None).

    Degrades like every other CV lane here: no OpenCV, no file, no lines → ``is_section
    = False`` with a note. A section that is not detected costs a depth reading; a
    section wrongly declared would attach internal geometry to an outside view, so the
    bar is deliberately set on the side of missing one.
    """
    if cv2 is None or np is None:
        return HatchResult(False, 0.0, 0, 0.0, (f"cv_unavailable:{CV_IMPORT_ERROR}",))
    if image_path is None or not Path(image_path).is_file():
        return HatchResult(False, 0.0, 0, 0.0, ("no_image",))
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return HatchResult(False, 0.0, 0, 0.0, ("unreadable_image",))
    height, width = img.shape[:2]
    if bbox is not None:
        x0, y0, x1, y1 = crop_box_pixels(bbox, width, height, pad=0.0)
        img = img[y0:y1, x0:x1]
        height, width = img.shape[:2]
    if height < 8 or width < 8:
        return HatchResult(False, 0.0, 0, 0.0, ("region_too_small",))

    edges = cv2.Canny(img, 50, 150)
    min_len = max(8, int(min(height, width) * 0.08))
    segments = cv2.HoughLinesP(
        edges, 1, 3.14159 / 360, threshold=30, minLineLength=min_len, maxLineGap=3
    )
    if segments is None or len(segments) < MIN_HATCH_LINES:
        return HatchResult(False, 0.0, 0, 0.0, ("too_few_lines",))

    angles: list[float] = []
    points: list[tuple[float, float]] = []
    for seg in segments:
        # OpenCV 4 gives each segment as (1, 4) and OpenCV 5 as (4,), so indexing
        # row 0 reads a scalar on 5 and raises. Flattening reads both.
        x1s, y1s, x2s, y2s = (float(v) for v in np.asarray(seg).reshape(-1)[:4])
        angles.append(float(np.degrees(np.arctan2(y2s - y1s, x2s - x1s))))
        points.append(((x1s + x2s) / 2.0, (y1s + y2s) / 2.0))

    angle, members = dominant_angle(angles)
    if len(members) < MIN_HATCH_LINES:
        return HatchResult(False, angle, len(members), 0.0, ("no_bundle",))

    # perpendicular offset of each member's midpoint from the origin, along the bundle
    normal = (-np.sin(np.radians(angle)), np.cos(np.radians(angle)))
    offsets = [points[i][0] * normal[0] + points[i][1] * normal[1] for i in members]
    hatched, spacing = looks_like_hatching(offsets)
    return HatchResult(hatched, angle, len(members), spacing, () if hatched else ("uneven_spacing",))
