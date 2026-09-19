"""§6.1 thick-ink face and interior voids. Missing ink → empty."""
from __future__ import annotations


def _empty(_binary=None):
    return {"face": (), "voids": ()}


def _run(binary):
    import cv2
    import numpy as np

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    thick = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel)
    contours, hier = cv2.findContours(thick, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    face = {True: lambda: (max(contours, key=cv2.contourArea).reshape(-1, 2).astype(float),), False: lambda: ()}[
        len(contours) > 0
    ]()
    children = ()
    if hier is not None and len(contours) > 1:
        children = tuple(
            {
                "points": contours[i].reshape(-1, 2).astype(float),
                "producer": "void",
                "kind": "circle",
            }
            for i, row in enumerate(hier[0])
            if int(row[3]) >= 0 and len(contours[i]) >= 8
        )
    return {"face": face, "voids": children}


_HAVE = {True: _run, False: _empty}


def measure(binary=None):
    return _HAVE[binary is not None](binary)
