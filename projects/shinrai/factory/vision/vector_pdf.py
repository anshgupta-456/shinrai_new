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
    texts: list[VectorText] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def is_drawing(self) -> bool:
        return len(self.segments) >= 4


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
    except Exception:  # noqa: BLE001
        return None
    vp = VectorPage(width_pt=float(width), height_pt=float(height))
    if width <= 0 or height <= 0:
        vp.notes.append("degenerate_page")
        return vp

    def norm(x: float, y: float) -> tuple[float, float]:
        return x / width, (height - y) / height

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
                    vp.segments.append((*norm(x0, y0), *norm(x1, y1)))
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
                        vp.segments.append((*norm(*current), *norm(px, py)))
                        current = (px, py)
                else:  # LINETO (and anything unknown, treated as a straight run)
                    if current is not None:
                        vp.segments.append((*norm(*current), *norm(px, py)))
                    current = (px, py)
                    bezier_run = 0
                if close and current is not None and start is not None and current != start:
                    vp.segments.append((*norm(*current), *norm(*start)))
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


def vector_outline(
    vp: VectorPage, *, min_area: float = MIN_AREA, max_area: float = MAX_AREA, tol: float = JOIN_TOL
) -> tuple[Box | None, list[tuple[float, float]] | None, list[str]]:
    """``(bbox, polygon, notes)`` of the part: the largest connected ink that is neither
    the frame nor noise. ``polygon`` is the exact loop when the ink chains into one,
    else the bbox's four corners."""
    notes: list[str] = []
    if not vp.segments:
        return None, None, ["no_segments"]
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
