"""§4A.3 / 5e — colour is evidence. It never merges into ink or changes a number.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Yellow highlighter is `customer_emphasis`. Red ink is `correction`.
A dark bar is `redaction`. Price is a named producer that contributes
nothing until the handwriting layer classifies it. All four always run.
"""
from __future__ import annotations

import numpy as np


def _nothing(_mask, _regions):
    return ()


def _bbox_of(ys, xs):
    return (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))


def _covers(bbox, regions):
    x0, y0, x1, y1 = bbox
    return tuple(
        region["id"]
        for region in regions
        if not (
            region["bbox"][2] <= x0
            or region["bbox"][0] >= x1
            or region["bbox"][3] <= y0
            or region["bbox"][1] >= y1
        )
    )


def _components(mask, kind, regions):
    """One pass for every bounding box, because OpenCV already made them.

    MEASURED 2026-09-21: this was `np.where(labels == index)` called TWICE
    per component, and each call scans the whole label image. On a real CAD
    page — 8.2 megapixels, and a greyscale scan promoted to RGB so the
    redaction producer sees every ink pixel as dark — that is thousands of
    components x 2 x 8.2M element comparisons, and `annotations` cost
    **224.7 s of a 500 s MEASURE**, the single largest item in the stage.

    `connectedComponentsWithStats` returns each label's bbox from the same
    pass that labels it. Identical answer, one scan."""
    import cv2

    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    boxes = tuple(_stat_bbox(stats[index]) for index in range(1, count))
    return tuple(
        {"type": kind, "bbox": box, "covers": _covers(box, regions)}
        for box in boxes
    )


def _stat_bbox(stat):
    """`cv2` gives x, y, w, h; `_bbox_of` gave an exclusive max. Same box."""
    x, y, w, h = (float(stat[0]), float(stat[1]), float(stat[2]), float(stat[3]))
    return (x, y, x + w, y + h)


def _yellow(rgb, regions):
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    return _components((r > 180) & (g > 180) & (b < 80), "customer_emphasis", regions)


def _red(rgb, regions):
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    return _components((r > 180) & (g < 80) & (b < 80), "correction", regions)


def _redaction(rgb, regions):
    dark = np.max(rgb, axis=2) < 40
    return _components(dark, "redaction", regions)


PRODUCERS = {
    "customer_emphasis": _yellow,
    "correction": _red,
    "redaction": _redaction,
    "price": lambda _rgb, _regions: (),
}


def measure(rgb, *, regions=(), geometry=()):
    page = np.asarray(rgb)
    return {
        "annotations": tuple(
            item for name in PRODUCERS for item in PRODUCERS[name](page, regions)
        ),
        "geometry": geometry,
    }
