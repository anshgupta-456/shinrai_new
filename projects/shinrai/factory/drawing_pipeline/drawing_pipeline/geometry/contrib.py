"""opencv-contrib (`ximgproc`) is one producer. Missing → empty set, not a branch.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`opencv-python-headless` and `opencv-contrib-python` must not both be
installed. This module never swaps in gray ink when ximgproc is absent.
"""
from __future__ import annotations


def ximgproc():
    import cv2

    return getattr(cv2, "ximgproc", None)


def _factory():
    xp = ximgproc()
    return getattr(xp, "createEdgeDrawing", None) if xp is not None else None


def edcircles(gray=None):
    return _ED[_factory() is not None and gray is not None](gray)


def edlines(gray=None):
    return _EDLINES[_factory() is not None and gray is not None](gray)


def fld(gray=None):
    return _FLD[_fld_factory() is not None and gray is not None](gray)


def _fld_factory():
    xp = ximgproc()
    return getattr(xp, "createFastLineDetector", None) if xp is not None else None


def _run_edcircles(gray):
    import cv2
    import numpy as np

    ed = cv2.ximgproc.createEdgeDrawing()
    img = np.asarray(gray)
    gray8 = {True: img, False: img[..., 0]}[img.ndim == 2]
    ed.detectEdges(gray8)
    ellipses = ed.detectEllipses()
    return _ELL[ellipses is not None](ellipses)


def _ellipses_to_seeds(ellipses):
    import numpy as np

    return tuple(
        {
            "points": _ellipse_points(row),
            "producer": "edcircles",
        }
        for row in np.asarray(ellipses).reshape(-1, ellipses.shape[-1])
    )


def _ellipse_points(row):
    import numpy as np

    cx, cy, w, h = (float(row[0]), float(row[1]), float(row[2]), float(row[3]))
    t = np.linspace(0.0, 2 * np.pi, 48, endpoint=False)
    return np.column_stack((cx + w * np.cos(t), cy + h * np.sin(t)))


def _run_edlines(gray):
    import cv2
    import numpy as np

    ed = cv2.ximgproc.createEdgeDrawing()
    img = np.asarray(gray)
    gray8 = {True: img, False: img[..., 0]}[img.ndim == 2]
    ed.detectEdges(gray8)
    lines = ed.detectLines()
    return _LINES[lines is not None](lines)


def _lines_to_seeds(lines):
    import numpy as np

    arr = np.asarray(lines).reshape(-1, 4)
    return tuple(
        {
            "points": np.array([[float(x0), float(y0)], [float(x1), float(y1)]], dtype=float),
            "producer": "edlines",
        }
        for x0, y0, x1, y1 in arr
    )


def _run_fld(gray):
    import cv2
    import numpy as np

    det = cv2.ximgproc.createFastLineDetector()
    img = np.asarray(gray)
    gray8 = {True: img, False: img[..., 0]}[img.ndim == 2]
    try:
        lines = det.detect(gray8)
    except cv2.error:
        return ()
    return _FLD_LINES[lines is not None](lines)


def _fld_seeds(lines):
    import numpy as np

    arr = np.asarray(lines).reshape(-1, 4)
    return tuple(
        {
            "points": np.array([[float(x0), float(y0)], [float(x1), float(y1)]], dtype=float),
            "producer": "fld",
        }
        for x0, y0, x1, y1 in arr
    )


def _empty(_payload=None):
    return ()


_ELL = {True: _ellipses_to_seeds, False: _empty}
_LINES = {True: _lines_to_seeds, False: _empty}
_ED = {True: _run_edcircles, False: _empty}
_EDLINES = {True: _run_edlines, False: _empty}
_FLD_LINES = {True: _fld_seeds, False: _empty}
_FLD = {True: _run_fld, False: _empty}
