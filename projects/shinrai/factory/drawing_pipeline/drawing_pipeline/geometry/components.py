"""Connected components via regionprops. Empty page → empty tuple."""
from __future__ import annotations


def _empty(_binary=None):
    return ()


def _prop(item):
    r0, c0, r1, c1 = item.bbox
    return {
        "bbox": (float(c0), float(r0), float(c1), float(r1)),
        "area": float(item.area),
        "eccentricity": float(item.eccentricity),
        "solidity": float(item.solidity),
        "orientation": float(item.orientation),
        "euler_number": int(item.euler_number),
        "producer": "regionprops",
    }


def _run(binary):
    import numpy as np
    from skimage.measure import label, regionprops

    ink = np.asarray(binary) < 128
    return tuple(_prop(item) for item in regionprops(label(ink)))


_HAVE = {True: _run, False: _empty}


def measure(binary=None):
    return _HAVE[binary is not None](binary)
