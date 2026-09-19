"""§6.1 skew from Radon and EDLines orientation. Absence → angle None."""
from __future__ import annotations

from drawing_pipeline.geometry.contrib import edlines


def _empty(_binary=None):
    return {"radon": None, "edlines": None, "angle": None, "confidence": 0.0}


def _radon_angle(binary):
    import numpy as np
    from skimage.transform import radon

    ink = (np.asarray(binary) < 128).astype(float)
    stride = max(1, int(np.ceil(max(ink.shape) / 256.0)))
    small = ink[::stride, ::stride]
    theta = np.linspace(0.0, 180.0, 180, endpoint=False)
    sinogram = radon(small, theta=theta, circle=False)
    peak = float(theta[int(np.argmax(np.sum(sinogram, axis=0)))])
    return peak


def _ed_angle(binary):
    import numpy as np

    pts_list = tuple(np.asarray(seed["points"], dtype=float) for seed in edlines(binary))
    angs = tuple(
        float(np.degrees(np.arctan2(pts[1, 1] - pts[0, 1], pts[1, 0] - pts[0, 0]))) % 180.0
        for pts in pts_list
        if pts.shape[0] >= 2
    )
    return {True: lambda: float(np.median(angs)), False: lambda: None}[len(angs) > 0]()


def _run(binary):
    radon_v = _radon_angle(binary)
    ed_v = _ed_angle(binary)
    return {
        "radon": radon_v,
        "edlines": ed_v,
        "angle": radon_v,
        "confidence": {True: 1.0, False: 0.5}[ed_v is not None],
    }


_HAVE = {True: _run, False: _empty}


def measure(binary=None):
    return _HAVE[binary is not None](binary)
