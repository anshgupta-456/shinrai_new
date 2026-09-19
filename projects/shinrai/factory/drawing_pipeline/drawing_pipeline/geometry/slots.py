"""§6.5 / R6 — elongated apertures are slots, not diameters."""
from __future__ import annotations


def _empty(_binary=None):
    return ()


def _slot(cx, cy, long, short, angle):
    return {
        "kind": "slot",
        "center": (float(cx), float(cy)),
        "length_px": float(long),
        "width_px": float(short),
        "angle": float(angle),
        "producer": "ellipse",
        "status": "proposed",
    }


def _skip(*_a):
    return None


_SLOT = {True: _slot, False: _skip}


def _one(contour, page_area):
    import cv2

    keep = len(contour) >= 5
    return {True: lambda: _from_ell(contour, page_area), False: _skip}[keep]()


def _from_ell(contour, page_area):
    import cv2

    (cx, cy), (w, h), angle = cv2.fitEllipse(contour)
    long, short = (max(w, h), min(w, h))
    area = float(cv2.contourArea(contour))
    elongated = short > 2.0 and long / max(short, 1e-9) >= 2.2
    not_page = area < 0.45 * page_area
    return _SLOT[elongated and not_page](cx, cy, long, short, angle)


def _run(binary):
    import cv2
    import numpy as np

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    page_area = float(ink.shape[0] * ink.shape[1])
    return tuple(filter(None, (_one(contour, page_area) for contour in contours)))


_HAVE = {True: _run, False: _empty}


def measure(binary=None):
    return _HAVE[binary is not None](binary)
