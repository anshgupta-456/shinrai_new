"""Exact geometry from a vector PDF — geometry from the ink, first slice.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A CAD-exported PDF carries the drawing as PATHS and the callouts as TEXT with
positions. The pipeline rasterised it at 200 DPI and then asked OCR for the numbers and
a blurred contour for the outline — on the re-scored corpus the raster outline of a
correct 495 x 660 plate was 13-cornered at aspect 0.83 against a true 0.75, which is the
whole reason the §6 silhouette check could not go hard. For a vector page every one of
those numbers was already exact in the file.

WHAT. ``extract_vector_page`` reads page 1's path segments and text runs through pdfium
(``pypdfium2`` is already a kernel dependency for rendering). ``vector_outline`` finds
the part the same way the raster lane does — connected ink, drop the frame and the
noise, keep the largest — but on exact segments, and returns the outline as a polygon
when the segments chain into one closed loop. ``vector_regions`` turns the text runs into
the region shape the dimension binder and the callout selector already consume, in the
ingest's unit (PDF points, top-left). ``write_outline_sidecar`` leaves the polygon beside
the rendered page so ``reprojection_masks`` can score against the exact outline instead
of the contour, with no signature change on the eight verify sites.

WHAT IT IS NOT. It reads no numbers into geometry: a text run is a region with a
position, and the number in it still goes through ``parse_ocr_dimensions`` under the
TRUST law. A scanned PDF (one image object, no paths) yields no segments and every
caller keeps the raster path. Béziers are chorded to their end points — enough for a
bounding box and a silhouette, not a claim about curvature.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Box = tuple[float, float, float, float]  # normalised, top-left origin
Seg = tuple[float, float, float, float]  # x0, y0, x1, y1 — normalised, top-left origin

SIDECAR_SUFFIX = ".vector-outline.json"
#: A component smaller than this fraction of the page is text, an arrow, a leader.
MIN_AREA = 0.01
#: Larger than this is the sheet frame.
MAX_AREA = 0.85
#: Endpoints closer than this (fraction of the page) are the same point.
JOIN_TOL = 0.004
#: Beyond this many path objects the page is a plot, not a drawing, and we stop reading.
MAX_OBJECTS = 20000


def vector_pdf_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_VECTOR_PDF", default=True)


@dataclass(frozen=True)
class VectorText:
    text: str
    bbox: Box            # normalised, top-left
    bbox_pt: Box         # PDF points, top-left origin — the ingest's canonical unit


@dataclass
class VectorPage:
    width_pt: float
    height_pt: float
    segments: list[Seg] = field(default_factory=list)
    #: Stroke width in points for each segment, in lockstep with ``segments``. A
    #: mechanical drawing states which lines are the PART and which are talking about
    #: it by how heavily they are drawn -- see `thick_segments`.
    widths: list[float] = field(default_factory=list)
    texts: list[VectorText] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def is_drawing(self) -> bool:
        return len(self.segments) >= 4


def normalised_point(
    x: float, y: float, w0: float, h0: float, rotation: int = 0
) -> tuple[float, float]:
    """A point in the page's own box, as a fraction of the page as DISPLAYED.

    ``x, y`` are PDF user space (origin bottom-left, y up) inside a box ``w0 x h0``.
    The result is origin TOP-LEFT and in ``[0, 1]``, which is what every consumer of
    this module already assumes.

    /Rotate is applied clockwise for display, so a 90 or 270 page is displayed
    ``h0 x w0``. The unrotated case is ``x / w0, (h0 - y) / h0`` -- exactly what this
    module always did -- so a sheet with no /Rotate goes through untouched.

    The property worth holding on to, and the one that was broken: a point inside the
    page maps inside the page, whatever the rotation.
    """
    r = int(rotation) % 360
    if r == 90:
        return y / h0, x / w0
    if r == 180:
        return (w0 - x) / w0, y / h0
    if r == 270:
        return (h0 - y) / h0, (w0 - x) / w0
    return x / w0, (h0 - y) / h0


def extract_vector_page(pdf_path: Path | str, page_index: int = 0) -> VectorPage | None:
    """Page ``page_index`` of ``pdf_path`` as exact segments and positioned text runs.

    ``None`` when pdfium is unavailable or the file cannot be opened; a page with no
    paths comes back with ``segments == []`` (``is_drawing`` False) — a scan, not an error.
    """
    try:
        import ctypes

        import pypdfium2 as pdfium
        from pypdfium2 import raw as C
    except Exception:  # noqa: BLE001 — pdfium missing: the raster lane is the lane
        return None
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
        if page_index >= len(doc):
            return None
        page = doc[page_index]
        width, height = page.get_size()
        # THE OBJECTS ARE IN THE UNROTATED PAGE; `get_size` REPORTS THE ROTATED ONE.
        # `get_objects` hands back coordinates in the page's own box, but `get_size`
        # already applies /Rotate -- so on a rotated sheet the two disagree and dividing
        # one by the other puts the drawing somewhere it is not.
        #
        # MEASURED 2026-09-12 on 7098-TN (/Rotate 270, box 595 x 842, reported 842 x 595):
        # every y became `(595 - py) / 595` with py running to 842, so the part's own
        # bounding box came out at y = -0.158 -- ABOVE the top of the page. All 32 ink
        # components failed as noise and the lane fell back to that impossible box. The
        # file states this outline as 634 exact segments; the reader was left to guess a
        # shape the drawing already contains, and it guessed a staircase.
        #
        # Not one sheet: ks225 and 074-NAM are 270, thirteen HX drawings are 90, three
        # more are 180.
        try:
            box = page.get_mediabox() or (0.0, 0.0, float(width), float(height))
            w0, h0 = float(box[2] - box[0]), float(box[3] - box[1])
            rotation = int(page.get_rotation() or 0) % 360
        except Exception:  # noqa: BLE001 — an unreadable box is the unrotated case
            w0, h0, rotation = float(width), float(height), 0
        if w0 <= 0 or h0 <= 0:
            w0, h0, rotation = float(width), float(height), 0
    except Exception:  # noqa: BLE001
        return None
    vp = VectorPage(width_pt=float(width), height_pt=float(height))
    if width <= 0 or height <= 0:
        vp.notes.append("degenerate_page")
        return vp
    if rotation:
        vp.notes.append(f"rotation={rotation}")

    def norm(x: float, y: float) -> tuple[float, float]:
        return normalised_point(x, y, w0, h0, rotation)

    stroke = 0.0

    def add(seg: Seg) -> None:
        """One segment, tagged with the stroke width of the object drawing it."""
        vp.segments.append(seg)
        vp.widths.append(stroke)

    textpage = None
    n_objects = 0
    try:
        for obj in page.get_objects():
            n_objects += 1
            if n_objects > MAX_OBJECTS:
                vp.notes.append("max_objects_reached")
                break
            try:
                left, bottom, right, top = obj.get_bounds()
            except Exception:  # noqa: BLE001
                continue
            if obj.type == C.FPDF_PAGEOBJ_TEXT:
                try:
                    if textpage is None:
                        textpage = page.get_textpage()
                    text = textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top)
                except Exception:  # noqa: BLE001
                    text = ""
                text = (text or "").strip()
                if not text:
                    continue
                x0, y0 = norm(left, top)
                x1, y1 = norm(right, bottom)
                vp.texts.append(VectorText(
                    text=text, bbox=(x0, y0, x1, y1),
                    bbox_pt=(float(left), float(height - top), float(right), float(height - bottom)),
                ))
                continue
            if obj.type != C.FPDF_PAGEOBJ_PATH:
                continue
            try:
                a, b, c, d, e, f = obj.get_matrix().get()
            except Exception:  # noqa: BLE001
                a, b, c, d, e, f = 1.0, 0.0, 0.0, 1.0, 0.0, 0.0
            # How heavily this object is drawn. `add` carries it onto every segment.
            stroke = 0.0
            try:
                _sw = ctypes.c_float()
                if C.FPDFPageObj_GetStrokeWidth(obj.raw, ctypes.byref(_sw)):
                    stroke = float(_sw.value)
            except Exception:  # noqa: BLE001 — no width is simply no evidence
                stroke = 0.0
            count = C.FPDFPath_CountSegments(obj.raw)
            pts: list[tuple[int, float, float, bool]] = []
            for i in range(count):
                seg = C.FPDFPath_GetPathSegment(obj.raw, i)
                x, y = ctypes.c_float(), ctypes.c_float()
                if not C.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y)):
                    continue
                px = a * x.value + c * y.value + e
                py = b * x.value + d * y.value + f
                pts.append((int(C.FPDFPathSegment_GetType(seg)), px, py, bool(C.FPDFPathSegment_GetClose(seg))))
            if not pts:
                continue
            # A nested (form) object's points are in its parent's space; pdfium reports
            # the page-space bounds either way. If the transformed points fall outside
            # those bounds the matrix chain was deeper than one — keep the bounds as a
            # box rather than place ink where it is not.
            xs, ys = [p[1] for p in pts], [p[2] for p in pts]
            slack = 1.0
            if min(xs) < left - slack or max(xs) > right + slack or min(ys) < bottom - slack or max(ys) > top + slack:
                corners = [(left, bottom), (right, bottom), (right, top), (left, top)]
                for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
                    add((*norm(x0, y0), *norm(x1, y1)))
                vp.notes.append("nested_object_boxed")
                continue
            current: tuple[float, float] | None = None
            start: tuple[float, float] | None = None
            bezier_run = 0
            for seg_type, px, py, close in pts:
                if seg_type == C.FPDF_SEGMENT_MOVETO:
                    current = start = (px, py)
                    bezier_run = 0
                elif seg_type == C.FPDF_SEGMENT_BEZIERTO:
                    bezier_run += 1
                    if bezier_run % 3 == 0 and current is not None:
                        add((*norm(*current), *norm(px, py)))
                        current = (px, py)
                else:  # LINETO (and anything unknown, treated as a straight run)
                    if current is not None:
                        add((*norm(*current), *norm(px, py)))
                    current = (px, py)
                    bezier_run = 0
                if close and current is not None and start is not None and current != start:
                    add((*norm(*current), *norm(*start)))
                    current = start
    except Exception as exc:  # noqa: BLE001 — a page we cannot walk is a page we read whole
        vp.notes.append(f"walk_failed:{type(exc).__name__}")
    vp.notes.append(f"segments={len(vp.segments)}")
    vp.notes.append(f"texts={len(vp.texts)}")
    return vp


# ── the outline ─────────────────────────────────────────────────────────────


def _components(segments: list[Seg], tol: float) -> list[list[int]]:
    """Segments joined by shared endpoints (within ``tol``), via a grid hash."""
    parent = list(range(len(segments)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    cell = max(tol, 1e-6)
    buckets: dict[tuple[int, int], list[int]] = {}
    for idx, (x0, y0, x1, y1) in enumerate(segments):
        for x, y in ((x0, y0), (x1, y1)):
            key = (int(math.floor(x / cell)), int(math.floor(y / cell)))
            buckets.setdefault(key, []).append(idx)
    for (kx, ky), members in buckets.items():
        first = members[0]
        for other in members[1:]:
            union(first, other)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == dy == 0:
                    continue
                neighbour = buckets.get((kx + dx, ky + dy))
                if neighbour:
                    union(first, neighbour[0])
    groups: dict[int, list[int]] = {}
    for idx in range(len(segments)):
        groups.setdefault(find(idx), []).append(idx)
    return list(groups.values())


def _chain_loop(segs: list[Seg], tol: float) -> list[tuple[float, float]] | None:
    """The segments as ONE closed loop of points, or None if they do not chain."""
    if len(segs) < 3:
        return None

    def same(p: tuple[float, float], q: tuple[float, float]) -> bool:
        return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol

    used = [False] * len(segs)
    start_idx = min(range(len(segs)), key=lambda i: (segs[i][1], segs[i][0]))
    used[start_idx] = True
    x0, y0, x1, y1 = segs[start_idx]
    loop = [(x0, y0), (x1, y1)]
    current = (x1, y1)
    for _ in range(len(segs) - 1):
        nxt = None
        for i, s in enumerate(segs):
            if used[i]:
                continue
            if same(current, (s[0], s[1])):
                nxt, end = i, (s[2], s[3])
                break
            if same(current, (s[2], s[3])):
                nxt, end = i, (s[0], s[1])
                break
        if nxt is None:
            return None
        used[nxt] = True
        current = end
        if same(current, loop[0]):
            return loop if all(used) else None
        loop.append(current)
    return loop if same(current, loop[0]) and all(used) else None


def thick_segments(
    segments: list[Seg], widths: list[float], *, ratio: float = 1.25
) -> list[int] | None:
    """Indices of the segments drawn in the HEAVIEST line weight, or ``None``.

    A mechanical drawing says which lines are the part and which are talking about the
    part by how heavily it draws them -- JIS thick for the visible outline, thin for
    dimension lines, extension lines, centrelines and leaders. The raster lane already
    reads the sheet this way (`ink_faces`: "the outline = the face the THICK lines
    enclose"); a vector PDF simply states it, so there is nothing to infer.

    MEASURED 2026-09-12 on 7098-TN: 245 path objects, nine of them at width 9.0 and the
    other 236 at 5.0. Taking the heavy nine leaves the plate and its three bores, and
    the plate chains into exactly the six vertices the drawing dimensions --
    (0,210) (338,210) (338,80) (220,80) (120,0) (0,10) -- diagonal and 10 mm taper
    included. With all 634 segments it never chained at all: the extension lines below
    the plate close a rectangle against the plate's own bottom edge, so the dimension
    run is a genuine cycle and no amount of cycle-finding can tell it from the part.

    ``None`` when the sheet does not make the distinction -- a single weight, no widths
    recorded, or classes too close together to be meant. Then the caller reads all the
    ink, exactly as before.
    """
    if not widths or len(widths) != len(segments):
        return None
    distinct = sorted({round(w, 3) for w in widths if w > 0})
    if len(distinct) < 2:
        return None
    heaviest, next_down = distinct[-1], distinct[-2]
    if heaviest < next_down * ratio:
        return None
    return [i for i, w in enumerate(widths) if round(w, 3) == heaviest]


def vector_bores(
    vp: VectorPage,
    outline: list[tuple[float, float]] | None,
    *,
    round_tol: float = 1.15,
) -> list[tuple[float, float, float]]:
    """The drilled holes the file itself draws: ``(cx, cy, diameter)``, page fractions.

    A vector PDF states its bores exactly as it states its boundary, and in the same
    heavy ink -- JIS draws a visible hole edge at the same weight as a visible outline.
    So this is the outline rule applied to what the outline encloses: take the heavy
    ink, drop the component that IS the part, and keep what is round and inside it.

    MEASURED 2026-09-12 on 7098-TN. Its three heavy rings give (64.9, 160.0),
    (64.9, 60.0) and (284.9, 145.0) mm at 24.4 diameter, against a sheet that states
    `3-φ24.5` at (65,160) (65,60) (285,145) -- every centre within 0.1 mm. The reader
    had been placing them at the VLM's (65,100) (118,50) (220,130), two of which fell
    outside the part.

    ROUNDNESS IS PHYSICAL, NOT NORMALISED. Page fractions have a different scale on each
    axis -- on this sheet 595 against 842 -- so a true circle measures 0.71 wide for its
    height in fractions and every bore would be rejected as an ellipse. The page's own
    dimensions put both axes back in the same units before the shape is judged.

    ``diameter`` is returned as a fraction of the page WIDTH, the axis the caller scales
    x by, so a single conversion serves both.
    """
    if not vp.segments or not vp.widths:
        return []
    heavy = thick_segments(vp.segments, vp.widths)
    if not heavy:
        return []
    segs = [vp.segments[i] for i in heavy]
    if not outline or len(outline) < 3:
        return []
    ox = [p[0] for p in outline]
    oy = [p[1] for p in outline]
    x0, x1, y0, y1 = min(ox), max(ox), min(oy), max(oy)
    span_x, span_y = x1 - x0, y1 - y0
    if span_x <= 0 or span_y <= 0:
        return []
    w_pt = float(vp.width_pt or 1.0)
    h_pt = float(vp.height_pt or 1.0)

    bores: list[tuple[float, float, float]] = []
    for comp in _components(segs, JOIN_TOL):
        xs = [v for i in comp for v in (segs[i][0], segs[i][2])]
        ys = [v for i in comp for v in (segs[i][1], segs[i][3])]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if w <= 0 or h <= 0:
            continue
        # The part itself, and anything of its order: a bore is a feature IN a part.
        if w >= span_x * 0.5 or h >= span_y * 0.5:
            continue
        physical = (w * w_pt, h * h_pt)
        long_, short = max(physical), min(physical)
        if short <= 0 or long_ / short > round_tol:
            continue
        cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        if not (x0 <= cx <= x1 and y0 <= cy <= y1):
            continue
        bores.append((cx, cy, w))
    # Reading order: down the page, then across. Stable, so a trace diff means a change.
    bores.sort(key=lambda b: (round(b[1], 4), round(b[0], 4)))
    return bores


def vector_outline(
    vp: VectorPage, *, min_area: float = MIN_AREA, max_area: float = MAX_AREA, tol: float = JOIN_TOL
) -> tuple[Box | None, list[tuple[float, float]] | None, list[str]]:
    """``(bbox, polygon, notes)`` of the part: the largest connected ink that is neither
    the frame nor noise. ``polygon`` is the exact loop when the ink chains into one,
    else the bbox's four corners."""
    notes: list[str] = []
    if not vp.segments:
        return None, None, ["no_segments"]
    # THE PART FIRST, IF THE SHEET SAYS WHICH LINES ARE THE PART. Reading the heavy ink
    # alone is what lets the loop close; read every line and the dimension runs below
    # the plate close cycles of their own against its edge. Falls through to the whole
    # page when the drawing draws everything the same weight, or when the heavy ink
    # does not resolve to an outline.
    heavy = thick_segments(vp.segments, vp.widths)
    if heavy and len(heavy) >= 3 and len(heavy) < len(vp.segments):
        lean = VectorPage(
            width_pt=vp.width_pt, height_pt=vp.height_pt,
            segments=[vp.segments[i] for i in heavy],
            widths=[vp.widths[i] for i in heavy],
        )
        bbox, polygon, sub = vector_outline(lean, min_area=min_area, max_area=max_area, tol=tol)
        if polygon is not None and "outline_bbox_fallback" not in sub:
            return bbox, polygon, [f"thick_ink={len(heavy)}/{len(vp.segments)}", *sub]
        notes.append(f"thick_ink_declined={len(heavy)}")
    best: tuple[float, Box, list[int]] | None = None
    rejected = 0
    for comp in _components(vp.segments, tol):
        xs = [v for i in comp for v in (vp.segments[i][0], vp.segments[i][2])]
        ys = [v for i in comp for v in (vp.segments[i][1], vp.segments[i][3])]
        bbox: Box = (min(xs), min(ys), max(xs), max(ys))
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        area = w * h
        if area > max_area or (w > 0.9 and h > 0.9) or area < min_area:
            rejected += 1
            continue
        if best is None or area > best[0]:
            best = (area, bbox, comp)
    notes.append(f"components_rejected={rejected}")
    if best is None:
        notes.append("no_outline_candidate")
        return None, None, notes
    _area, bbox, comp = best
    polygon = _chain_loop([vp.segments[i] for i in comp], tol)
    if polygon is None:
        x0, y0, x1, y1 = bbox
        polygon = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        notes.append("outline_bbox_fallback")
    else:
        notes.append(f"outline_loop={len(polygon)}")
    return bbox, polygon, notes


def vector_regions(vp: VectorPage, *, page: int = 1) -> list[dict[str, Any]]:
    """Text runs as ingest-shaped regions (bbox in PDF points, top-left origin)."""
    return [
        {
            "id": f"vt{i + 1}",
            "page": page,
            "bbox": [round(v, 3) for v in t.bbox_pt],
            "text": t.text,
            "confidence": 1.0,
            "source": "vector_pdf",
        }
        for i, t in enumerate(vp.texts)
    ]


# ── the sidecar for the re-projection mask ──────────────────────────────────


def sidecar_path(page_png: Path | str) -> Path:
    return Path(str(page_png) + SIDECAR_SUFFIX)


def write_outline_sidecar(
    page_png: Path | str,
    polygon: list[tuple[float, float]],
    bbox: Box,
    page_pt: tuple[float, float],
    *,
    source: str = "vector_pdf",
    bores: list[tuple[float, float, float]] | None = None,
) -> Path | None:
    """Leave the outline beside the rendered page. Best-effort; never raises.

    ``page_pt`` is the page size in the polygon's own units — points for a vector page,
    pixels for the raster ink lane; the mask fit is scale-invariant either way.
    """
    try:
        target = sidecar_path(page_png)
        payload = {
            "source": source,
            "polygon": [[round(float(x), 6), round(float(y), 6)] for x, y in polygon],
            "bbox": [round(float(v), 6) for v in bbox],
            "page_pt": [float(page_pt[0]), float(page_pt[1])],
        }
        if bores:
            # The bores the same heavy ink draws, in the same frame as the polygon.
            payload["bores"] = [
                [round(float(cx), 6), round(float(cy), 6), round(float(d), 6)]
                for cx, cy, d in bores
            ]
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(target)
        return target
    except Exception:  # noqa: BLE001
        return None


def read_outline_sidecar(page_png: Path | str) -> dict[str, Any] | None:
    try:
        target = sidecar_path(page_png)
        if not target.is_file():
            return None
        data = json.loads(target.read_text(encoding="utf-8"))
        poly = data.get("polygon")
        if not isinstance(poly, list) or len(poly) < 3:
            return None
        return data
    except Exception:  # noqa: BLE001
        return None
