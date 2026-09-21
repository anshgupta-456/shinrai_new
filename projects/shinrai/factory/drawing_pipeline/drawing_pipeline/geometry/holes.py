"""§4.3 / 5b / Test 5 — holes are pixel fits; millimetres are not invented.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Hough, RANSAC and EDCircles propose. Taubin owns centre and radius_px.
Missing opencv-contrib is `()`. A missing dimension does not become a
fabricated diameter_mm — the feature stays `proposed`.
"""
from __future__ import annotations

from drawing_pipeline.geometry.contrib import edcircles
from drawing_pipeline.geometry.engine import measure as keep


def _as_gray(gray):
    import numpy as np

    img = np.asarray(gray)
    return {True: img, False: img[..., 0]}[img.ndim == 2]


def _edge_xy(gray):
    import cv2
    import numpy as np

    edges = cv2.Canny(_as_gray(gray), 50, 150)
    ys, xs = np.where(edges > 0)
    return np.column_stack((xs.astype(float), ys.astype(float)))


def _ring_near(cloud, circ):
    import numpy as np

    cx, cy, radius = (float(circ[0]), float(circ[1]), float(circ[2]))
    pad = radius + 3.0
    local = cloud[
        (cloud[:, 0] >= cx - pad)
        & (cloud[:, 0] <= cx + pad)
        & (cloud[:, 1] >= cy - pad)
        & (cloud[:, 1] <= cy + pad)
    ]
    dist = np.hypot(local[:, 0] - cx, local[:, 1] - cy)
    pts = local[np.abs(dist - radius) < 3.0]
    return {"kind": "circle", "points": pts, "producer": "hough"}


def _hough_found(found, edges):
    import numpy as np

    ys, xs = np.where(edges > 0)
    cloud = np.column_stack((xs.astype(float), ys.astype(float)))
    return tuple(_ring_near(cloud, row) for row in found.reshape(-1, 3))


def _empty(_a=None, _b=None):
    return ()


_HOUGH = {True: _hough_found, False: _empty}


def _hough(gray):
    import cv2

    img = _as_gray(gray)
    found = cv2.HoughCircles(
        img, cv2.HOUGH_GRADIENT, 1.2, 20, param1=80, param2=18, minRadius=8, maxRadius=80
    )
    edges = cv2.Canny(img, 50, 150)
    return _HOUGH[found is not None](found, edges)


def _inliers(pts, inliers):
    return ({"kind": "circle", "points": pts[inliers], "producer": "ransac"},)


_IN = {True: _inliers, False: lambda *_a: ()}


#: RANSAC draws its samples at random, so an unseeded call makes this producer
#: — and therefore the whole pipeline — depend on how much of the global RNG
#: earlier work happened to consume. MEASURED: `test_golden_cad_ink_job_is_stable`
#: passes alone and fails inside the full suite, which is exactly that, and it
#: makes `test_same_input_same_output` a claim the tree could not honour.
#: §7A.1: "a score that oscillates is not a measurement."
RANSAC_SEED = 0


def _ransac_fit(pts):
    from skimage.measure import CircleModel, ransac

    _model, inliers = ransac(
        pts, CircleModel, min_samples=3, residual_threshold=2.0, max_trials=50,
        rng=RANSAC_SEED,
    )
    return _IN[inliers is not None and int(inliers.sum()) >= 12](pts, inliers)


_RANSAC = {True: _ransac_fit, False: _empty}


def _ransac(gray):
    pts = _edge_xy(gray)
    return _RANSAC[len(pts) >= 12](pts)


def _from_gray(gray):
    from drawing_pipeline.geometry.faces import measure as faces_measure
    from drawing_pipeline.geometry.hole_symbols import measure as hole_symbols_measure

    voids = tuple(_as_candidate(seed) for seed in faces_measure(gray)["voids"])
    marks = tuple(_as_candidate(seed) for seed in hole_symbols_measure(gray))
    return _hough(gray) + _ransac(gray) + _ellipses(gray) + voids + marks


def _ellipses(gray):
    import cv2
    import numpy as np

    img = _as_gray(gray)
    ink = (img < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    page_area = float(img.shape[0] * img.shape[1])
    return tuple(
        filter(None, (_ellipse_seed(contour, page_area) for contour in contours))
    )


def _ellipse_seed(contour, page_area):
    import cv2
    import numpy as np

    if len(contour) < 5:
        return None
    try:
        (cx, cy), (w, h), _ang = cv2.fitEllipse(contour)
    except cv2.error:
        return None
    area = float(cv2.contourArea(contour))
    if area > 0.2 * page_area or min(w, h) < 6:
        return None
    t = np.linspace(0.0, 2 * np.pi, 48, endpoint=False)
    pts = np.column_stack((cx + (w / 2.0) * np.cos(t), cy + (h / 2.0) * np.sin(t)))
    return {"kind": "circle", "points": pts, "producer": "ellipse"}


_GRAY = {True: _from_gray, False: _empty}


def _as_candidate(seed):
    return {
        "kind": seed.get("kind", "circle"),
        "points": seed["points"],
        "producer": seed.get("producer", "hough"),
    }


def _as_hole(entity):
    return {
        "kind": "circle",
        "center": entity["center"],
        "radius": entity["radius"],
        "radius_px": entity["radius"],
        "residual": entity["residual"],
        "producer": entity["producer"],
        "sources": entity.get("sources"),
        "model_only": entity.get("model_only", False),
        "status": "proposed",
    }


def measure(gray=None, seeds=()):
    injected = tuple(_as_candidate(s) for s in seeds)
    ink = _GRAY[gray is not None](gray) + tuple(_as_candidate(s) for s in edcircles(gray))
    return tuple(_as_hole(entity) for entity in keep(injected + ink))
