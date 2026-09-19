"""§6.1.1 SAM — a mask is a proposal. Taubin / the contour owns the number."""
from __future__ import annotations


def propose(*, mask=None, weights=None, **_discarded):
    """`_discarded` is where a model's own radius/centre go to die."""
    del weights
    return _HAVE[mask is not None](mask)


def _from_mask(mask):
    import cv2
    import numpy as np

    ink = (np.asarray(mask) > 0).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return _CONTOURS[len(contours) > 0](contours)


def _pts(contours):
    import cv2
    import numpy as np

    pts = max(contours, key=cv2.contourArea).reshape(-1, 2).astype(float)
    return ({"kind": "circle", "points": pts, "producer": "sam"},)


_CONTOURS = {True: _pts, False: lambda _c: ()}


def _empty(_mask=None):
    return ()


_HAVE = {True: _from_mask, False: _empty}
