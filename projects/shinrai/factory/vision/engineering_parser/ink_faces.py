"""The part's outline as the FACE its thick lines enclose — the raster ink lane, slice one.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. ``geometry_cv.detect_part_outline`` traces the ink BLOB: it closes small gaps and
takes the largest contour, so every leader and extension line that touches the outline
becomes part of the shape — on the re-scored corpus a correct 495 x 660 plate came out as
a 13-cornered polygon at aspect 0.83 against a true 0.75, which capped its silhouette IoU
at 0.78 and kept §6 advisory. The vector lane fixed that for CAD PDFs by reading exact
segments. Most customer sheets are scans.

WHAT. A drawing states its own outline by LINE WEIGHT: JIS and ISO draw visible edges
thick (≈0.5–0.7 mm) and dimension, extension, leader, hatch and centre lines thin
(≈0.25 mm). A morphological opening at ≈0.35 mm keeps only the thick strokes. What those
strokes ENCLOSE — the connected components of the remaining background — are the faces
of the drawing: the outside, the part's interior, each hole's interior. The largest face
that touches no page edge and is not the sheet frame IS the part, and its outer boundary
is the outline as a clean polygon: leaders cannot join it, because a leader is thin, and
a feature dimension drawn inside the part cannot split it, for the same reason.

WHAT IT IS NOT. It reads no numbers and places nothing: it yields a polygon and, for
circular faces inside the part, hole CANDIDATES in pixels for a later scale to bind.
Hand sketches drawn at one weight leave no thick ink, or an outline that is not
watertight, and both come back ``None`` — the caller keeps the contour lane.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

CV_IMPORT_ERROR = ""
try:
    import cv2
    import numpy as np
except ImportError as exc:  # pragma: no cover — additive; callers degrade
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    CV_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: Strokes thinner than this are thin lines by the drafting convention.
THICK_MM = _frac("FACTORY_INK_THICK_MM", 0.35)
#: The rendered page's DPI when the caller does not say (the API renders at this).
DEFAULT_DPI = _frac("FACTORY_SKETCH_RENDER_DPI", 200.0)
#: A face smaller than this fraction of the page is a hole, a glyph counter, or noise.
MIN_FACE_FRAC = _frac("FACTORY_INK_MIN_FACE_FRAC", 0.012)
#: Larger than this is the inside of the sheet frame, not a part.
MAX_FACE_FRAC = _frac("FACTORY_INK_MAX_FACE_FRAC", 0.82)
#: A face spanning more than this of BOTH page axes is the inside of the frame however
#: small its area fraction — a wide margin makes the frame's interior 0.77 of the page,
#: under the ceiling above and still not a part (the contour lane's rule, kept).
MAX_SPAN_FRAC = _frac("FACTORY_INK_MAX_SPAN_FRAC", 0.85)
#: Polygon simplification, as a fraction of the boundary length.
APPROX_EPS_FRAC = _frac("FACTORY_INK_APPROX_EPS", 0.004)
#: A face inside the part is a hole candidate at or above this circularity.
HOLE_MIN_CIRCULARITY = _frac("FACTORY_INK_HOLE_CIRCULARITY", 0.7)
#: Hole candidates below this fraction of the page are glyph counters (the inside of a 0).
HOLE_MIN_FRAC = _frac("FACTORY_INK_HOLE_MIN_FRAC", 0.0002)
#: Two faces whose boundaries differ in weight by less than this are drawn at the same
#: line weight, and area decides between them. 0.10 mm sits inside the JIS gap between a
#: thin line (0.25 mm) and a visible outline (0.5-0.7 mm), so it separates the two classes
#: without splitting either.
WEIGHT_MARGIN_MM = _frac("FACTORY_INK_WEIGHT_MARGIN_MM", 0.10)

Box = tuple[float, float, float, float]


def ink_faces_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_INK_FACES", default=True)


@dataclass(frozen=True)
class HoleCandidate:
    center: tuple[float, float]  # normalised, top-left
    radius_px: float
    circularity: float


@dataclass(frozen=True)
class InkFace:
    polygon: list[tuple[float, float]]   # normalised, top-left, outer boundary
    bbox: Box                            # normalised
    px_bbox: tuple[float, float, float, float]   # the face: the stroke's INNER edge
    page_px: tuple[int, int]
    area_frac: float
    corner_count: int
    holes: list[HoleCandidate] = field(default_factory=list)
    #: The outline stroke's width in pixels, measured outward from the face edge. A
    #: dimension is drawn to the stroke's centreline, so the face under-measures the
    #: part by one stroke width; ``centerline_px_bbox`` puts that back.
    stroke_px: float = 0.0

    @property
    def aspect(self) -> float:
        w = self.px_bbox[2] - self.px_bbox[0]
        h = self.px_bbox[3] - self.px_bbox[1]
        return (w / h) if h > 0 else 0.0

    @property
    def centerline_px_bbox(self) -> tuple[float, float, float, float]:
        half = self.stroke_px / 2.0
        x0, y0, x1, y1 = self.px_bbox
        return (x0 - half, y0 - half, x1 + half, y1 + half)

    @property
    def centerline_px_extent(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.centerline_px_bbox
        return (x1 - x0, y1 - y0)


def _stroke_width(thick: "np.ndarray", x: int, y: int, w: int, h: int, *, limit: int = 40) -> float:
    """The outline's stroke width, walked outward from the face's four edges."""
    height, width = thick.shape[:2]
    cy, cx = min(height - 1, y + h // 2), min(width - 1, x + w // 2)
    runs: list[int] = []
    for start, step, axis in ((x - 1, -1, "x"), (x + w, 1, "x"), (y - 1, -1, "y"), (y + h, 1, "y")):
        count = 0
        pos = start
        while 0 <= pos < (width if axis == "x" else height) and count < limit:
            ink = thick[cy, pos] if axis == "x" else thick[pos, cx]
            if not ink:
                break
            count += 1
            pos += step
        if count:
            runs.append(count)
    if not runs:
        return 0.0
    runs.sort()
    return float(runs[len(runs) // 2])


def _boundary_weight_px(
    ink: "np.ndarray",
    labels: "np.ndarray",
    label: int,
    box: tuple[int, int, int, int],
    *,
    ring_px: int = 6,
) -> float:
    """The stroke width, in pixels, of the ink that BOUNDS one face.

    ``_stroke_width`` walks outward from four edge midpoints of the already-opened mask,
    which is enough to report a number and not enough to tell two faces apart: the opening
    and its dilation normalise widths, and four samples can each land on a different line.
    This reads the RAW ink around the whole boundary — dilate the face, subtract it, and
    take the median of twice the distance transform where that ring meets ink.

    Measured on normaldrawing_1 at 200 dpi: the plate's boundary is 0.71 mm, the dimension
    block's below it is 0.51 mm. That is the JIS distinction between a visible outline and
    an extension line, and it survives a scan.
    """
    x, y, w, h = box
    height, width = ink.shape[:2]
    pad = ring_px + 12
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(width, x + w + pad), min(height, y + h + pad)
    sub_ink = ink[y0:y1, x0:x1]
    if sub_ink.size == 0:
        return 0.0
    region = (labels[y0:y1, x0:x1] == label).astype(np.uint8) * 255
    k = np.ones((2 * ring_px + 1, 2 * ring_px + 1), np.uint8)
    ring = cv2.bitwise_and(cv2.dilate(region, k), cv2.bitwise_not(region))
    dist = cv2.distanceTransform(sub_ink, cv2.DIST_L2, 5)
    vals = dist[(ring > 0) & (sub_ink > 0)] * 2.0
    return float(np.median(vals)) if vals.size else 0.0


def thick_kernel_px(dpi: float | None = None) -> int:
    d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI
    return max(2, int(round(THICK_MM * d / 25.4)))


def thick_ink(gray: "np.ndarray", kernel_px: int) -> "np.ndarray":
    """Binary ink with every stroke thinner than ``kernel_px`` removed (opening).

    No blur before the threshold, deliberately: a 3 x 3 Gaussian turns a one-pixel line
    into a three-pixel grey band, and on a page with no true black Otsu keeps the band
    as ink — measured on a one-weight sketch, which then produced a "thick" outline. The
    weight filter has to see strokes at their real width; speckle is what the opening
    removes anyway.
    """
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_px, kernel_px))
    opened = cv2.morphologyEx(ink, cv2.MORPH_OPEN, k)
    # One pixel of dilation makes a watertight loop out of strokes that met corner to
    # corner; it cannot close a real gap, which is what keeps a broken sketch honest.
    return cv2.dilate(opened, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)


def thick_extent_within(
    image_path: Path | None, bbox_norm: Box, *, dpi: float | None = None
) -> tuple[Box, tuple[float, float]] | None:
    """The bbox of the THICK ink inside a page region — a secondary view's outline as
    drawn, normalised, plus its pixel extent. ``None`` when there is none. Never raises."""
    if cv2 is None or np is None or image_path is None or not Path(image_path).is_file():
        return None
    try:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
        height, width = img.shape[:2]
        x0 = max(0, int(bbox_norm[0] * width))
        y0 = max(0, int(bbox_norm[1] * height))
        x1 = min(width, int(bbox_norm[2] * width) + 1)
        y1 = min(height, int(bbox_norm[3] * height) + 1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        thick = thick_ink(img[y0:y1, x0:x1], thick_kernel_px(dpi))
        ys, xs = np.nonzero(thick)
        if xs.size == 0:
            return None
        ex0, ex1 = x0 + int(xs.min()), x0 + int(xs.max())
        ey0, ey1 = y0 + int(ys.min()), y0 + int(ys.max())
        # The extent of a stroked outline is its outer edge; the centreline is half a
        # stroke inward on each side — the same correction ``InkFace`` makes.
        stroke = max(0.0, _stroke_width_at(thick, int(xs.min()), int(ys.min()), int(xs.max() - xs.min()), int(ys.max() - ys.min())))
        half = stroke / 2.0
        norm = ((ex0 + half) / width, (ey0 + half) / height, (ex1 - half) / width, (ey1 - half) / height)
        return norm, (float(ex1 - ex0) - stroke, float(ey1 - ey0) - stroke)
    except Exception:  # noqa: BLE001
        return None


def _stroke_width_at(thick: "np.ndarray", x: int, y: int, w: int, h: int, *, limit: int = 40) -> float:
    """Stroke width measured INWARD from an outer bbox (the outline's outer edge)."""
    height, width = thick.shape[:2]
    cy, cx = min(height - 1, y + h // 2), min(width - 1, x + w // 2)
    runs: list[int] = []
    for start, step, axis in ((x, 1, "x"), (x + w, -1, "x"), (y, 1, "y"), (y + h, -1, "y")):
        count, pos = 0, start
        while 0 <= pos < (width if axis == "x" else height) and count < limit:
            ink = thick[cy, pos] if axis == "x" else thick[pos, cx]
            if not ink:
                break
            count += 1
            pos += step
        if count:
            runs.append(count)
    if not runs:
        return 0.0
    runs.sort()
    return float(runs[len(runs) // 2])


def part_face(image_path: Path | None, *, dpi: float | None = None) -> tuple[InkFace | None, list[str]]:
    """The part's face on the page, or ``None`` with the reason. Never raises."""
    if cv2 is None or np is None:
        return None, [f"cv_unavailable:{CV_IMPORT_ERROR}"]
    if image_path is None or not Path(image_path).is_file():
        return None, ["no_image"]
    try:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None, ["unreadable_image"]
        height, width = img.shape[:2]
        if height < 16 or width < 16:
            return None, ["image_too_small"]
        page_area = float(width * height)
        k = thick_kernel_px(dpi)
        thick = thick_ink(img, k)
        notes = [f"kernel_px={k}"]
        if int(cv2.countNonZero(thick)) == 0:
            return None, [*notes, "no_thick_ink"]

        background = (thick == 0).astype(np.uint8)
        n, labels, stats, _centroids = cv2.connectedComponentsWithStats(background, connectivity=4)
        notes.append(f"faces={max(0, n - 1)}")
        candidates: list[tuple[float, int]] = []
        frames = 0
        for label in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[label][:5])
            if x == 0 or y == 0 or x + w >= width or y + h >= height:
                continue  # touches the page edge: the outside, or the margin
            if w / width > MAX_SPAN_FRAC and h / height > MAX_SPAN_FRAC:
                frames += 1
                continue  # spans the page both ways: the inside of the sheet frame
            frac = area / page_area
            if frac < HOLE_MIN_FRAC:
                continue
            candidates.append((frac, label))
        if frames:
            notes.append(f"frames={frames}")
        parts = [(f, l) for f, l in candidates if MIN_FACE_FRAC <= f <= MAX_FACE_FRAC]
        if not parts:
            # Two states arrive here that need opposite fixes, and one note cannot tell
            # them apart. Either the ink encloses NOTHING — leaders and dimension lines
            # drawn across the part cut its interior open, or the outline was never
            # watertight — which is a premise failure, not a threshold; or a real face
            # was found and the band rejected it, which IS a threshold. Measured on 48
            # real misses (2026-09-05): 35 of the first kind, 13 of the second, whose
            # best candidates ran 0.00054–0.0096 against a 0.012 floor. `no_part_face`
            # is kept as the note callers already read; the reason rides beside it.
            best = max((f for f, _ in candidates), default=0.0)
            if best <= 0.0:
                why = "no_enclosed_candidate"
            elif best < MIN_FACE_FRAC:
                why = f"below_band(best={best:.5f})"
            else:
                why = f"above_band(best={best:.5f})"
            return None, [*notes, "no_part_face", why]
        # A part outline is the HEAVY line; an annotation block is bounded by thin ones.
        # Area alone picks the emptiest enclosed region, and a dimension block is empty by
        # construction while a part's interior is eaten by holes, centrelines and leaders.
        # Measured on normaldrawing_1 (2026-09-05): the block below the part took 0.0419 of
        # the page against the plate's 0.0381 and won, giving an outline of 2774 x 610 px
        # for a plate that is 2762 x 1339 — the width right by luck, the height meaningless.
        # Weight separates them cleanly there (0.71 mm vs 0.51 mm), so weight leads and
        # area only breaks ties among faces drawn at the same weight.
        if len(parts) > 1:
            _ti, raw_ink = cv2.threshold(
                img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
            )
            weights = {
                label: _boundary_weight_px(
                    raw_ink, labels, label, tuple(int(v) for v in stats[label][:4])
                )
                for _f, label in parts
            }
            notes.append(
                "face_weights_px=" + ",".join(
                    f"{label}:{weights[label]:.1f}" for _f, label in sorted(parts, reverse=True)
                )
            )
            margin_px = WEIGHT_MARGIN_MM * (float(dpi) if dpi and dpi > 0 else DEFAULT_DPI) / 25.4
            heaviest = max(weights.values())
            kept = [(f, label) for f, label in parts if weights[label] >= heaviest - margin_px]
            if kept and len(kept) < len(parts):
                notes.append(f"weight_dropped={len(parts) - len(kept)}")
                parts = kept
        part_frac, part_label = max(parts)
        mask = (labels == part_label).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None, [*notes, "no_face_contour"]
        contour = max(contours, key=cv2.contourArea)
        perimeter = float(cv2.arcLength(contour, True))
        approx = cv2.approxPolyDP(contour, APPROX_EPS_FRAC * perimeter, True)
        pts = [(float(p[0][0]), float(p[0][1])) for p in approx]
        if len(pts) < 3:
            return None, [*notes, "degenerate_face"]
        x, y, w, h = cv2.boundingRect(contour)
        px_bbox = (float(x), float(y), float(x + w), float(y + h))
        stroke = _stroke_width(thick, x, y, w, h)
        notes.append(f"stroke_px={stroke:g}")

        holes: list[HoleCandidate] = []
        for frac, label in candidates:
            if label == part_label or frac >= MIN_FACE_FRAC:
                continue
            hx, hy, hw, hh, harea = (int(v) for v in stats[label][:5])
            if not (x <= hx and hy >= y and hx + hw <= x + w and hy + hh <= y + h):
                continue
            hmask = (labels == label).astype(np.uint8) * 255
            hcontours, _ = cv2.findContours(hmask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if not hcontours:
                continue
            hc = max(hcontours, key=cv2.contourArea)
            hp = float(cv2.arcLength(hc, True))
            circ = (4.0 * math.pi * float(harea) / (hp * hp)) if hp > 0 else 0.0
            if circ < HOLE_MIN_CIRCULARITY:
                continue
            holes.append(HoleCandidate(
                center=((hx + hw / 2.0) / width, (hy + hh / 2.0) / height),
                radius_px=math.sqrt(float(harea) / math.pi),
                circularity=float(circ),
            ))
        notes.append(f"holes={len(holes)}")
        face = InkFace(
            polygon=[(px / width, py / height) for px, py in pts],
            bbox=(x / width, y / height, (x + w) / width, (y + h) / height),
            px_bbox=px_bbox,
            page_px=(int(width), int(height)),
            area_frac=float(part_frac),
            corner_count=len(pts),
            holes=holes,
            stroke_px=stroke,
        )
        return face, notes
    except Exception as exc:  # noqa: BLE001 — a page we cannot read is read by the old lane
        return None, [f"ink_faces_failed:{type(exc).__name__}"]
