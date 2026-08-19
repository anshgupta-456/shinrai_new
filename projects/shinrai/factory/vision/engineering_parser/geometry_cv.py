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


def detect_part_outline(image_path: Path | None) -> tuple[PartOutline | None, int, list[str]]:
    """Find the part's outer boundary. Returns (outline, rejected_count, notes).

    Strategy: binarise → close small gaps → external contours → reject the page
    frame (too large), noise (too small) and title-block/dimension rails (too
    extreme an aspect) → keep the largest survivor. The largest closed non-frame
    shape on an engineering drawing is the part; that is what the border exists to
    frame.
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

    best: PartOutline | None = None
    best_area = 0.0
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
        aspect = max(bw / bh, bh / bw)
        if aspect > MAX_ASPECT:
            rejected += 1
            continue                      # title block, dimension rail, table row
        if area <= best_area:
            continue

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
        best_area = area
        best = PartOutline(
            points=[(px / w, py / h) for px, py in pts],
            bbox=(x / w, y / h, (x + bw) / w, (y + bh) / h),
            area_frac=frac,
            is_rectangular=bool(len(pts) == 4 and rect_fill >= RECT_FILL_MIN),
            corner_count=len(pts),
            px_bbox=(float(x), float(y), float(x + bw), float(y + bh)),
            is_circular=is_circ,
            circularity=float(circularity),
        )

    if best is None:
        notes.append("no_outline_candidate")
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


def extract_cv_geometry(
    image_path: Path | None,
    *,
    page: int = 1,
    circle_accumulator: float | None = None,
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

    outline, rejected, notes = detect_part_outline(image_path)
    if outline is None:
        return CVGeometry(available=True, outline=None, rejected_contours=rejected, notes=notes)

    circle_res = detect_circles(image_path, page=page, accumulator_threshold=circle_accumulator)
    holes: list[HoleInPart] = []
    if circle_res.available and circle_res.circles:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            h, w = img.shape[:2]
            holes = _holes_within(outline, circle_res.circles, float(w), float(h))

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
