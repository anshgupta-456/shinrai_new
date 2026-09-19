"""§6.1 Harris corners with sub-pixel refinement. Missing peaks → empty tuple."""
from __future__ import annotations


def _empty(_binary=None):
    return ()


def _pt(peak, sub):
    import numpy as np

    use_peak = bool(np.any(np.isnan(sub)))
    row, col = {True: peak, False: sub}[use_peak]
    return (float(col), float(row))


def _run(binary):
    import numpy as np
    from skimage.feature import corner_harris, corner_peaks, corner_subpix

    ink = (np.asarray(binary) < 128).astype(float)
    peaks = corner_peaks(corner_harris(ink), min_distance=5, threshold_rel=0.1)
    sub = corner_subpix(ink, peaks, window_size=7)
    filled = {True: sub, False: peaks}[sub is not None]
    return tuple(_pt(peak, refined) for peak, refined in zip(peaks, filled))


_HAVE = {True: _run, False: _empty}


def measure(binary=None):
    return _HAVE[binary is not None](binary)
