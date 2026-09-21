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


def _box(row):
    # A connectedComponentsWithStats row is [x, y, w, h, area]: x and y are the leftmost
    # and topmost pixel, so (x, y, x + w, y + h) is exactly what _bbox_of computes from
    # the pixels — (xs.min, ys.min, xs.max + 1, ys.max + 1) — without visiting them.
    x, y, w, h = (int(value) for value in row[:4])
    return (float(x), float(y), float(x + w), float(y + h))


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
    import cv2

    # ONE labelling pass that also returns every component's box. The previous form
    # re-scanned the WHOLE page (`labels == index`) twice per component. Profiled
    # 2026-09-21 on one customer drawing page (7306x5189, 1,215 dark components): that
    # single expression cost 238 s of a 434 s job — 55 % — about 92 billion pixel reads
    # to learn boxes the labelling had already found. Same 8-connectivity, same
    # labelling, so the components, their order and their boxes are unchanged
    # (test_geometry_annotations pins old == new on random and real-shaped masks).
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    return tuple(
        {
            "type": kind,
            "bbox": _box(stats[index]),
            "covers": _covers(_box(stats[index]), regions),
        }
        for index in range(1, count)
    )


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
