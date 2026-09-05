"""Every closed region the ink bounds, proposed — the callouts decide which is the part.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. ``ink_faces`` answers "where is the part?" with ONE region: the largest background
face the thick strokes enclose. Five attempts to make that work on the real corpus were
measured and refuted (``PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md``) — closing, render
resolution, opening kernel, stroke-width filtering, and dropping the weight filter. They
fail for one reason: **enclosure alone cannot tell a part's outer boundary from its bore.**
Line weight was what made enclosure sufficient and this corpus does not follow the
convention, so dropping the weight filter returns the ring's Ø50 bore as confidently as it
would return the Ø61 part — a wrong answer a silhouette check would then confirm.

What resolves it is printed on the drawing: ``Ø61`` labels the outer circle and ``Ø50`` the
bore, and the pipeline already reads both. So this lane stops guessing and proposes ALL
closed regions with the geometry a callout can bind against.

THE PRIMITIVE IS THE FILLED REGION, not the enclosed face. A part with internal features has
no single enclosing face: the ring's interior is split by its bore and its annulus split
again by nine holes and a centreline.

    threshold ─ SEAL ─ FILL ─ BRIDGE ─ DESPUR ─ components

* **SEAL** (≈0.4 mm): a thresholded thin curve has antialiasing pinholes, and ONE pinhole
  connects the interior to the page exterior. Measured: without it the ring's bore belongs
  to the 87 % background region that touches the page border, and nothing is enclosed.
* **FILL**: every background component that does not touch the page border. In a line
  drawing the material is white, so this recovers the part's footprint, holes included.
* **BRIDGE** (≈1.8 mm): reconnect a region a construction line drew across — centrelines
  and section lines sever a part into halves.
* **DESPUR** (≈1.2 mm): remove leaders, dimension lines and text spurs. SAFE here and only
  here: a filled region is a blob, so an opening cannot erode it into dashes. Opening the
  STROKES is what eroded the circles into dashes and caused four of the five refutations.

Two constraints are measured, not chosen: **BRIDGE ≥ DESPUR** (a 0.9 mm bridge under a
1.2 mm open leaves the ring split, because the open erodes the bridge it just built), and
**DESPUR runs on the filled mask, never on the strokes.**

WHAT IT DOES NOT SOLVE. Inner regions are reported as found, fragments and all. A
centreline drawn across a bore cuts it into quadrants and there is no morphological repair:
the line separating a bore from its annulus is exactly as wide as the centreline crossing
it (measured — a 6 px re-join merged the ring's bore into its annulus). Distinguishing the
two needs a line's EXTENT, not its width. The consequence is deliberate and safe: a
fragmented bore never binds, so ``Ø50`` is reported unbound rather than bound to a quadrant.
The BOUNDARY is what this lane delivers.

WHAT IT IS NOT. It reads no numbers, emits no dimension, and names no part. It has no size
floor, because ``MIN_FACE_FRAC`` is what cuts through the real distribution and a small part
on a big sheet is a legitimate candidate — binding, not area, is what promotes one. A
candidate nothing binds to is not a part: callers must not fall back to the largest, which
is exactly how the refuted lane returned the bore.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field, replace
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


#: Pinhole seal. Below one stroke width, so it cannot bridge a real gap.
SEAL_MM = _frac("FACTORY_INK_LOOP_SEAL_MM", 0.4)
#: Reconnect a region severed by a construction line drawn across it.
BRIDGE_MM = _frac("FACTORY_INK_LOOP_BRIDGE_MM", 1.8)
#: Remove leaders, dimension lines and text spurs from the FILLED region.
OPEN_MM = _frac("FACTORY_INK_LOOP_OPEN_MM", 1.2)
#: The page's render resolution when the caller does not say.
DEFAULT_DPI = _frac("FACTORY_SKETCH_RENDER_DPI", 200.0)
#: Spanning more than this of BOTH axes is the sheet frame, not a part.
MAX_SPAN_FRAC = _frac("FACTORY_INK_MAX_SPAN_FRAC", 0.85)
#: ...but the both-axes rule is an AND, and a frame that is wide-but-not-quite slips it:
#: measured on 182-260302, a quotation-form border spanning 0.839 x 0.934 missed the guard
#: by 0.011 and its interior swallowed the whole drawing, leaving ONE candidate at 0.776 of
#: the page. Bbox COVERAGE catches the same object without needing both axes to qualify
#: separately. A part cannot occupy this much of a sheet that also carries a title block and
#: dimension rows — the frame, the form border and the table around them can.
MAX_BBOX_FRAC = _frac("FACTORY_INK_LOOP_MAX_BBOX_FRAC", 0.70)


#: A filled region this rectangular may be a table cell. Below it, it is a shape.
CELL_RECT_MIN = _frac("FACTORY_INK_LOOP_CELL_RECT", 0.85)
#: Edge coordinates within this many pixels are the same ruled line.
CELL_EDGE_TOL_PX = _frac("FACTORY_INK_LOOP_CELL_EDGE_PX", 6.0)
#: A rectangle sharing this many edges with OTHER rectangles is in a grid, not alone.
CELL_MIN_ALIGNED = int(_frac("FACTORY_INK_LOOP_CELL_ALIGNED", 3))


def _table_cells(boxes: list[tuple[int, int, int, int, int]]) -> set[int]:
    """Indices of regions that are cells of a ruled table rather than part interiors.

    WHY. Filling every enclosed region turns a form's table into solid blocks — measured on
    182-260302, a quotation form whose 305 cells became one mass that the part joined
    through its own dimension lines, so the part was rejected with the frame.

    THE RULE IS STRUCTURAL, not a size cut-off: a table cell is a RECTANGLE whose ruled
    edges are SHARED with its neighbours, because one line draws a whole row or column. A
    part interior is bounded by its own outline and lines up with nothing. Circles never
    qualify, so a hole pattern — the repeated feature that a size rule would confuse with a
    grid — is untouched.
    """
    rects: list[int] = []
    for i, (x, y, w, h, area) in enumerate(boxes):
        if w <= 0 or h <= 0:
            continue
        if area / float(w * h) >= CELL_RECT_MIN:
            rects.append(i)
    if len(rects) < CELL_MIN_ALIGNED + 1:
        return set()

    def shared(idx: int, pick) -> int:
        a, b = pick(boxes[idx])
        n = 0
        for j in rects:
            if j == idx:
                continue
            c, d = pick(boxes[j])
            if min(abs(a - c), abs(a - d), abs(b - c), abs(b - d)) <= CELL_EDGE_TOL_PX:
                n += 1
        return n

    out: set[int] = set()
    for i in rects:
        xs = shared(i, lambda r: (r[0], r[0] + r[2]))
        ys = shared(i, lambda r: (r[1], r[1] + r[3]))
        # a grid member lines up on BOTH axes; a lone rectangle beside a margin does not
        if xs >= CELL_MIN_ALIGNED and ys >= CELL_MIN_ALIGNED:
            out.add(i)
    return out


def table_guard_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_INK_LOOP_TABLE_GUARD", default=True)


def _is_frame(w: float, h: float, width: int, height: int) -> bool:
    """A region that is the sheet frame rather than a part, by span or by coverage."""
    if w / width > MAX_SPAN_FRAC and h / height > MAX_SPAN_FRAC:
        return True
    return (w * h) / float(width * height) > MAX_BBOX_FRAC
#: Below this fraction of the page a region is a glyph counter, not a boundary candidate.
#: It is NOT a part-size floor: it only keeps text out of the candidate list.
NOISE_FRAC = _frac("FACTORY_INK_LOOP_NOISE_FRAC", 0.0002)
#: Ceiling on the candidate list, so a page of text cannot flood the resolver.
MAX_CANDIDATES = int(_frac("FACTORY_INK_LOOP_MAX", 24))
#: How deep to recurse into containers. page -> frame -> panel -> part is the deepest
#: real sheet seen, so 3 covers it; each level is another pass over a smaller image.
MAX_LEVEL = int(_frac("FACTORY_INK_LOOP_MAX_LEVEL", 3))
#: A candidate smaller than this fraction of its OWN image contains nothing worth finding.
CONTAINER_MIN_FRAC = _frac("FACTORY_INK_LOOP_CONTAINER_FRAC", 0.05)
#: ...and it must have this many inner regions, i.e. something is drawn inside it.
CONTAINER_MIN_INNER = int(_frac("FACTORY_INK_LOOP_CONTAINER_INNER", 3))
#: Two polygons agreeing this closely are one candidate found at two levels.
DEDUPE_IOU = _frac("FACTORY_INK_LOOP_DEDUPE_IOU", 0.9)
#: Polygon simplification, as a fraction of the boundary length.
APPROX_EPS_FRAC = _frac("FACTORY_INK_APPROX_EPS", 0.004)

Box = tuple[float, float, float, float]


def loop_candidates_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_INK_LOOPS", default=False)


@dataclass(frozen=True)
class InnerRegion:
    """A closed region inside a candidate. Whether it is a bore, a hole or just material
    subdivided by a centreline is BINDING's decision, not this lane's."""

    center: tuple[float, float]           # normalised, top-left
    center_px: tuple[float, float]
    enclosing_d_px: float
    circularity: float
    area_frac: float


@dataclass(frozen=True)
class LoopCandidate:
    id: str
    polygon: list[tuple[float, float]]    # normalised, top-left, outer boundary
    bbox: Box                             # normalised
    px_bbox: tuple[float, float, float, float]
    page_px: tuple[int, int]
    area_frac: float
    #: ``4πA/P²`` — 1.0 is a circle. What tells a Ø callout it may bind here.
    circularity: float
    #: ``minEnclosingCircle`` diameter: what a Ø callout binds AGAINST.
    enclosing_d_px: float
    centroid: tuple[float, float]         # normalised
    inner_regions: list[InnerRegion] = field(default_factory=list)
    #: Boundary stroke width. The fill includes the stroke, so the region's edge is the
    #: stroke's OUTER edge while a dimension is drawn to its centreline.
    stroke_px: float = 0.0
    source: str = "ink_loop"
    #: 0 on the page itself, 1 inside a container, and so on. **Not a rank**: a plate on a
    #: bare sheet is level 0 and the same plate on a form is level 2, so binding decides.
    level: int = 0
    #: The candidate this one was found inside, if any.
    parent: str | None = None

    @property
    def centerline_d_px(self) -> float:
        """The enclosing diameter corrected to the stroke's centreline."""
        return max(0.0, self.enclosing_d_px - self.stroke_px)

    @property
    def aspect(self) -> float:
        w = self.px_bbox[2] - self.px_bbox[0]
        h = self.px_bbox[3] - self.px_bbox[1]
        return (w / h) if h > 0 else 0.0

    def as_record(self) -> dict:
        return {
            "id": self.id,
            "bbox": [round(v, 5) for v in self.bbox],
            "area_frac": round(self.area_frac, 5),
            "circularity": round(self.circularity, 3),
            "enclosing_d_px": round(self.enclosing_d_px, 1),
            "centerline_d_px": round(self.centerline_d_px, 1),
            "stroke_px": round(self.stroke_px, 2),
            "aspect": round(self.aspect, 3),
            "polygon_points": len(self.polygon),
            "level": self.level,
            "parent": self.parent,
            "inner_regions": [
                {
                    "center": [round(v, 5) for v in r.center],
                    "enclosing_d_px": round(r.enclosing_d_px, 1),
                    "circularity": round(r.circularity, 3),
                    "area_frac": round(r.area_frac, 5),
                }
                for r in self.inner_regions
            ],
            "source": self.source,
        }


def _px(mm: float, dpi: float, *, floor: int = 3) -> int:
    return max(floor, int(round(mm * dpi / 25.4)))


def _circularity(contour) -> float:
    peri = float(cv2.arcLength(contour, True))
    if peri <= 0:
        return 0.0
    return float(4.0 * math.pi * cv2.contourArea(contour) / (peri * peri))


def solid_regions(
    gray: "np.ndarray", *, dpi: float | None = None
) -> tuple["np.ndarray", "np.ndarray", list[str]]:
    """``(solid, filled_labels, notes)`` — the filled/bridged/de-spurred mask, plus the
    labelled background regions that were filled (the inner-region candidates)."""
    d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI
    seal_px, bridge_px, open_px = _px(SEAL_MM, d), _px(BRIDGE_MM, d), _px(OPEN_MM, d)
    notes = [f"seal_px={seal_px}", f"bridge_px={bridge_px}", f"open_px={open_px}"]
    if bridge_px < open_px:
        # Measured: the open erodes the bridge it just built and the region stays split.
        bridge_px = open_px
        notes.append(f"bridge_raised_to_open={bridge_px}")

    _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    sealed = cv2.morphologyEx(
        ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (seal_px, seal_px))
    )
    height, width = sealed.shape[:2]

    background = (sealed == 0).astype(np.uint8)
    n, labels, stats, _c = cv2.connectedComponentsWithStats(background, connectivity=4)
    inner = np.zeros(n, dtype=bool)
    frame_interiors = 0
    for label in range(1, n):
        x, y, w, h, _a = (int(v) for v in stats[label][:5])
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue  # the page exterior
        if _is_frame(w, h, width, height):
            # The INSIDE of the sheet frame. Filling it makes the whole drawing one blob
            # and the part vanishes into it — measured on 182-260302, a single component
            # at 0.776 of the page. The frame's interior is exterior as far as parts go.
            frame_interiors += 1
            continue
        inner[label] = True
    if table_guard_enabled():
        idx = [label for label in range(1, n) if inner[label]]
        boxes = [tuple(int(v) for v in stats[label][:5]) for label in idx]
        cells = _table_cells(boxes)
        for k in cells:
            inner[idx[k]] = False
        if cells:
            notes.append(f"table_cells_skipped={len(cells)}")
    notes.append(f"filled={int(inner.sum())}")
    if frame_interiors:
        notes.append(f"frame_interiors_skipped={frame_interiors}")

    filled = sealed.copy()
    if inner.any():
        filled[inner[labels]] = 255
    filled = cv2.morphologyEx(
        filled, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (bridge_px, bridge_px))
    )
    solid = cv2.morphologyEx(
        filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (open_px, open_px))
    )
    # the filled background regions, still labelled, are the inner-region candidates
    filled_labels = np.where(inner[labels], labels, 0)
    return solid, filled_labels, notes




def _candidates_in(
    img, *, dpi: float, level: int, offset: tuple[int, int],
    page_px: tuple[int, int], parent: str | None, counter: list[int],
) -> tuple[list[LoopCandidate], list[str]]:
    """Candidates in one image, then RECURSIVELY inside each container it finds.

    ``offset`` is this image's origin on the page, so every coordinate reported is in PAGE
    space no matter how deep the recursion goes — a polygon relative to a crop would
    silently corrupt every downstream mask and binding.
    """
    height, width = img.shape[:2]
    page_w, page_h = page_px
    ox, oy = offset
    local_area = float(width * height)
    page_area = float(page_w * page_h)

    solid, filled_labels, notes = solid_regions(img, dpi=dpi)
    notes = [f"L{level}:{n}" for n in notes]
    if int(cv2.countNonZero(solid)) == 0:
        return [], [*notes, f"L{level}:no_solid_region"]

    _t, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 5)

    n, labels, stats, centroids = cv2.connectedComponentsWithStats(solid, connectivity=8)
    rejected_border = rejected_frame = rejected_noise = 0
    rows: list[tuple[float, int]] = []
    for label in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[label][:5])
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            rejected_border += 1
            continue
        if _is_frame(w, h, width, height):
            rejected_frame += 1
            continue
        # noise is judged against THIS image: a glyph is a glyph in any crop
        if area / local_area < NOISE_FRAC:
            rejected_noise += 1
            continue
        rows.append((area / local_area, label))
    notes += [
        f"L{level}:rejected_border={rejected_border}",
        f"L{level}:rejected_frame={rejected_frame}",
        f"L{level}:rejected_noise={rejected_noise}",
    ]
    rows.sort(reverse=True)
    if len(rows) > MAX_CANDIDATES:
        notes.append(f"L{level}:level_capped={len(rows) - MAX_CANDIDATES}")
        rows = rows[:MAX_CANDIDATES]

    # Inner-region geometry, reported AS FOUND — fragments included. A centreline drawn
    # across a bore cuts it into quadrants, and there is no morphological repair: the line
    # separating a bore from its annulus is exactly as wide as the centreline crossing it
    # (measured — a 6 px re-join merged the ring's bore into its annulus). Telling them
    # apart needs a line's EXTENT, not its width. A fragmented bore simply never binds.
    inner_by_label: dict[int, tuple[float, float, float, float, float]] = {}
    in_n, in_labels, in_stats, in_cent = cv2.connectedComponentsWithStats(
        (filled_labels > 0).astype(np.uint8), connectivity=4
    )
    for il in range(1, in_n):
        _ix, _iy, _iw, _ih, iarea = (int(v) for v in in_stats[il][:5])
        if iarea / local_area < NOISE_FRAC:
            continue
        m = (in_labels == il).astype(np.uint8) * 255
        cnts, _h = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        (_cx, _cy), radius = cv2.minEnclosingCircle(c)
        inner_by_label[il] = (
            float(in_cent[il][0]), float(in_cent[il][1]),
            float(2.0 * radius), _circularity(c), iarea / page_area,
        )

    out: list[LoopCandidate] = []
    containers: list[tuple[LoopCandidate, int, int, int, int]] = []
    for frac, label in rows:
        mask = (labels == label).astype(np.uint8) * 255
        cnts, _h = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        contour = max(cnts, key=cv2.contourArea)
        peri = float(cv2.arcLength(contour, True))
        approx = cv2.approxPolyDP(contour, APPROX_EPS_FRAC * peri, True)
        pts = [(float(pt[0][0]), float(pt[0][1])) for pt in approx]
        if len(pts) < 3:
            continue
        (_cx, _cy), radius = cv2.minEnclosingCircle(contour)
        bx, by, bw, bh = cv2.boundingRect(contour)

        samples = [
            float(dist[min(height - 1, max(0, int(pt[1]))), min(width - 1, max(0, int(pt[0])))])
            for pt in pts
        ]
        live = sorted(s for s in samples if s > 0)
        stroke = float(2.0 * live[len(live) // 2]) if live else 0.0

        inners: list[InnerRegion] = []
        for il, (icx, icy, idia, icirc, iarea_frac) in inner_by_label.items():
            if mask[min(height - 1, max(0, int(icy))), min(width - 1, max(0, int(icx)))]:
                inners.append(
                    InnerRegion(
                        center=((icx + ox) / page_w, (icy + oy) / page_h),
                        center_px=(icx + ox, icy + oy),
                        enclosing_d_px=idia,
                        circularity=icirc,
                        area_frac=iarea_frac,
                    )
                )
        inners.sort(key=lambda r: -r.enclosing_d_px)

        counter[0] += 1
        cand = LoopCandidate(
            id=f"L{level}#{counter[0]}",
            polygon=[((px + ox) / page_w, (py + oy) / page_h) for px, py in pts],
            bbox=((bx + ox) / page_w, (by + oy) / page_h,
                  (bx + bw + ox) / page_w, (by + bh + oy) / page_h),
            px_bbox=(float(bx + ox), float(by + oy), float(bx + bw + ox), float(by + bh + oy)),
            page_px=(page_w, page_h),
            area_frac=float(cv2.contourArea(contour)) / page_area,
            circularity=_circularity(contour),
            enclosing_d_px=float(2.0 * radius),
            centroid=((float(centroids[label][0]) + ox) / page_w,
                      (float(centroids[label][1]) + oy) / page_h),
            inner_regions=inners,
            stroke_px=stroke,
            level=level,
            parent=parent,
        )
        out.append(cand)
        if (
            level + 1 <= MAX_LEVEL
            and frac >= CONTAINER_MIN_FRAC
            and len(inners) >= CONTAINER_MIN_INNER
        ):
            containers.append((cand, bx, by, bw, bh))

    # ── recurse ─────────────────────────────────────────────────────────────
    # Crop to the container and INSET past its own boundary stroke, so that boundary
    # becomes the sub-image's border and the existing border rejection removes it. What
    # remains is analysed by this same code with nothing above it — the situation the
    # lane already handles well.
    for cand, bx, by, bw, bh in containers:
        inset = max(2, int(round(cand.stroke_px)) + 1)
        x0, y0 = bx + inset, by + inset
        x1, y1 = bx + bw - inset, by + bh - inset
        if x1 - x0 < 16 or y1 - y0 < 16:
            continue
        sub = img[y0:y1, x0:x1]
        kids, knotes = _candidates_in(
            sub, dpi=dpi, level=level + 1, offset=(ox + x0, oy + y0),
            page_px=page_px, parent=cand.id, counter=counter,
        )
        out.extend(kids)
        notes.extend(knotes)
    return out, notes


def _poly_iou(a: LoopCandidate, b: LoopCandidate, *, grid: int = 128) -> float:
    """IoU of two candidate polygons, rasterised over their union box. Cheap, and exact
    enough for a 0.9 duplicate test. Never raises."""
    try:
        ax0, ay0, ax1, ay1 = a.bbox
        bx0, by0, bx1, by1 = b.bbox
        ux0, uy0 = min(ax0, bx0), min(ay0, by0)
        ux1, uy1 = max(ax1, bx1), max(ay1, by1)
        uw, uh = ux1 - ux0, uy1 - uy0
        if uw <= 0 or uh <= 0:
            return 0.0

        def raster(c: LoopCandidate):
            m = np.zeros((grid, grid), np.uint8)
            pts = np.array(
                [[int((x - ux0) / uw * (grid - 1)), int((y - uy0) / uh * (grid - 1))]
                 for x, y in c.polygon], np.int32
            )
            cv2.fillPoly(m, [pts], 255)
            return m

        ma, mb = raster(a), raster(b)
        inter = int(cv2.countNonZero(cv2.bitwise_and(ma, mb)))
        union = int(cv2.countNonZero(cv2.bitwise_or(ma, mb)))
        return inter / union if union else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _dedupe(cands: list[LoopCandidate]) -> tuple[list[LoopCandidate], int]:
    """The same part can arrive at two levels. Two polygons at IoU >= DEDUPE_IOU are one
    candidate; keep the DEEPER, which was analysed with less above it."""
    keep: list[LoopCandidate] = []
    dropped = 0
    for c in sorted(cands, key=lambda c: -c.level):
        dup = False
        for k in keep:
            biggest = max(c.area_frac, k.area_frac, 1e-9)
            if abs(c.area_frac - k.area_frac) > 0.5 * biggest:
                continue  # cheap prefilter: very different sizes are not duplicates
            if _poly_iou(c, k) >= DEDUPE_IOU:
                dup = True
                break
        if dup:
            dropped += 1
        else:
            keep.append(c)
    return keep, dropped


def loop_candidates(
    image_path: Path | None, *, dpi: float | None = None
) -> tuple[list[LoopCandidate], list[str]]:
    """Every closed region the ink bounds, at every nesting level. Never raises.

    A sheet nests containers — frame, form border, drawing panel — and each one swallows
    what it contains when filled, so a single global pass can only answer at one level.
    This proposes at all of them and leaves the choice to binding.
    """
    if cv2 is None or np is None:
        return [], [f"cv_unavailable:{CV_IMPORT_ERROR}"]
    if image_path is None or not Path(image_path).is_file():
        return [], ["no_image"]
    try:
        img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return [], ["unreadable_image"]
        height, width = img.shape[:2]
        if height < 16 or width < 16:
            return [], ["image_too_small"]
        d = float(dpi) if dpi and dpi > 0 else DEFAULT_DPI

        cands, notes = _candidates_in(
            img, dpi=d, level=0, offset=(0, 0), page_px=(width, height),
            parent=None, counter=[0],
        )
        notes.append(f"levels={len(sorted({c.level for c in cands}))}")

        cands, dropped = _dedupe(cands)
        if dropped:
            notes.append(f"deduped={dropped}")

        # Cap FAIRLY across levels: taking the biggest N globally would let a page of
        # level-0 clutter crowd out the level the part is actually on. Round-robin by
        # level, largest first within each, and say what was dropped — a silent cap
        # reads as "these were all the candidates".
        by_level: dict[int, list[LoopCandidate]] = {}
        for c in cands:
            by_level.setdefault(c.level, []).append(c)
        for group in by_level.values():
            group.sort(key=lambda c: -c.area_frac)
        ordered: list[LoopCandidate] = []
        while len(ordered) < len(cands):
            took = False
            for lv in sorted(by_level):
                if by_level[lv]:
                    ordered.append(by_level[lv].pop(0))
                    took = True
            if not took:
                break
        if len(ordered) > MAX_CANDIDATES:
            notes.append(f"capped={len(ordered) - MAX_CANDIDATES}")
            ordered = ordered[:MAX_CANDIDATES]

        rename = {c.id: f"loop{i + 1}" for i, c in enumerate(ordered)}
        final = [
            replace(c, id=rename[c.id], parent=rename.get(c.parent) if c.parent else None)
            for c in ordered
        ]
        notes.append(f"candidates={len(final)}")
        return final, notes
    except Exception as exc:  # noqa: BLE001 — additive; a proposal never breaks a job
        return [], [f"error:{type(exc).__name__}"]
