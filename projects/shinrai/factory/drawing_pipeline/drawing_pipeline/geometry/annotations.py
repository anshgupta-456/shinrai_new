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
    import cv2

    count, labels = cv2.connectedComponents(mask.astype(np.uint8), 8)
    return tuple(
        {
            "type": kind,
            "bbox": _bbox_of(*np.where(labels == index)),
            "covers": _covers(_bbox_of(*np.where(labels == index)), regions),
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
