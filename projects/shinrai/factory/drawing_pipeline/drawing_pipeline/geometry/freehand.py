"""§4A.2 / 5f — freehand producers always run. sheet_style is recorded, never a branch.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A gapped rectangle still yields an outline (closure is a score). Dot-blobs
are holes Hough is not asked to find. Quantity boxes are regions, not parsed
counts. The same functions run on a clean CAD sheet and contribute nothing
when they find nothing.
"""
from __future__ import annotations

import numpy as np

import re

from drawing_pipeline.geometry.fitting import circle as taubin

QTY = re.compile(r"[×xX]\s*(\d+)|(\d+)\s*枚")


def _nothing(_binary=None):
    return ()


def _longest(contours):
    import cv2

    chosen = max(contours, key=lambda contour: cv2.arcLength(contour, False))
    return chosen.reshape(-1, 2).astype(float)


_CONTOURS = {True: _longest, False: lambda _c: np.zeros((0, 2))}


def _outline(binary):
    import cv2

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = _CONTOURS[len(contours) > 0](contours)
    return _POLY[len(pts) > 8](pts)


def _simplify(pts):
    import cv2

    peri = cv2.arcLength(pts.astype(np.float32), False)
    approx = cv2.approxPolyDP(pts.astype(np.float32), 0.02 * peri, False).reshape(-1, 2)
    return (
        {
            "points": tuple(map(tuple, approx.astype(float))),
            "closed_score": float(np.linalg.norm(pts[0] - pts[-1])),
            "producer": "stroke_graph",
        },
    )


_POLY = {True: _simplify, False: lambda _p: ()}


def _blob_ok(area, page_area, w, h):
    return 12.0 < area < 0.02 * page_area and 0.6 < w / h < 1.7 and 0.6 < h / w < 1.7


def _edge_points(binary, x, y, w, h):
    import cv2

    crop = (np.asarray(binary)[y : y + h, x : x + w] < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(crop, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = _CONTOURS[len(contours) > 0](contours)
    return pts + np.array((x, y), dtype=float)


def _as_hole(pts, index):
    fitted = taubin(pts)
    return _HOLE[fitted["ok"]](fitted, index)


def _emit_hole(fitted, index):
    return {
        "id": f"blob_{index}",
        "kind": "circle",
        "center": fitted["center"],
        "radius_px": fitted["radius"],
        "residual": fitted["residual"],
        "producer": "dot_blob",
        "status": "proposed",
    }


_HOLE = {True: _emit_hole, False: lambda *_a: None}


def _blobs(binary):
    import cv2

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    _n, _labels, stats, _cent = cv2.connectedComponentsWithStats(ink, 8)
    h, w = ink.shape
    page_area = float(h * w)
    raw = tuple(
        _as_hole(
            _edge_points(
                binary,
                int(stats[i, cv2.CC_STAT_LEFT]),
                int(stats[i, cv2.CC_STAT_TOP]),
                int(stats[i, cv2.CC_STAT_WIDTH]),
                int(stats[i, cv2.CC_STAT_HEIGHT]),
            ),
            i,
        )
        for i in range(1, stats.shape[0])
        if _blob_ok(
            float(stats[i, cv2.CC_STAT_AREA]),
            page_area,
            float(max(stats[i, cv2.CC_STAT_WIDTH], 1)),
            float(max(stats[i, cv2.CC_STAT_HEIGHT], 1)),
        )
    )
    return tuple(filter(None, raw))


def _style(binary, outline, holes):
    del binary
    return {
        True: "hand_drawn",
        False: "cad_ink",
    }[len(outline) > 0 and outline[0]["closed_score"] > 3.0 or len(holes) > 0]


def _qty_of(text):
    match = QTY.search(text or "")
    return {True: lambda m: int(m.group(1) or m.group(2)), False: lambda _m: None}[match is not None](
        match
    )


def _quantity(_binary, regions):
    hits = tuple(
        {
            "bbox": region["bbox"],
            "quantity": _qty_of(region.get("text", "")),
            "producer": "boxed_quantity",
            "ocr_ref": region.get("id"),
        }
        for region in regions
        if _qty_of(region.get("text", "")) is not None
    )
    return hits


PRODUCERS = {
    "outline": _outline,
    "holes": _blobs,
    "quantity_boxes": _quantity,
}


def measure(binary, *, regions=()):
    outline = PRODUCERS["outline"](binary)
    holes = PRODUCERS["holes"](binary)
    boxes = PRODUCERS["quantity_boxes"](binary, regions)
    return {
        "outline": outline,
        "holes": holes,
        "quantity_boxes": boxes,
        "sheet_style": _style(binary, outline, holes),
    }
