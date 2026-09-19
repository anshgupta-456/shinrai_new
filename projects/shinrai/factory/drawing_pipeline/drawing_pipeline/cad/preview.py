"""§11.7 `preview.png` — cockpit raster of the derived 2D drawing.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

OpenSCAD stays the fast preview path in the product cockpit. Here the
pixels are the same marks `cad.drawing` already owns, so a missing kernel
still yields a sheet the operator can glance at. No outline is `()`.
"""
from __future__ import annotations

from drawing_pipeline.cad.drawing import marks_of, size_of

SCALE = 4.0
PAD_PX = 40


def preview(ir=None, cad=None, **_k):
    ir_body = ir or {}
    width, height = size_of(ir_body)
    return {True: lambda: _raster(ir_body, width, height), False: lambda: ()}[width > 0 and height > 0]()


def _raster(ir_body, width, height):
    import cv2
    import numpy as np

    w = max(int(width * SCALE) + 2 * PAD_PX, 64)
    h = max(int(height * SCALE) + 2 * PAD_PX, 64)
    image = np.full((h, w, 3), 255, dtype=np.uint8)
    for mark in marks_of(ir_body):
        _DRAW[mark["kind"]](image, mark)
    ok, buf = cv2.imencode(".png", image)
    return {True: lambda: {"png": buf.tobytes(), "width_px": w, "height_px": h}, False: lambda: ()}[bool(ok)]()


def _px(x, y, image):
    return int(PAD_PX + float(x) * SCALE), int(image.shape[0] - (PAD_PX + float(y) * SCALE))


def _rect(image, mark):
    import cv2

    x0, y0 = _px(mark["x"], mark["y"], image)
    x1, y1 = _px(mark["x"] + mark["w"], mark["y"] + mark["h"], image)
    cv2.rectangle(image, (x0, y1), (x1, y0), (0, 0, 0), 1)


def _circle(image, mark):
    import cv2

    cx, cy = _px(mark["x"], mark["y"], image)
    cv2.circle(image, (cx, cy), max(int(mark["r"] * SCALE), 1), (0, 0, 0), 1)


def _text(image, mark):
    import cv2

    x, y = _px(mark["x"], mark["y"], image)
    cv2.putText(image, str(mark["value"]), (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 1, cv2.LINE_AA)


_DRAW = {"rect": _rect, "circle": _circle, "text": _text}

__all__ = ["preview"]
