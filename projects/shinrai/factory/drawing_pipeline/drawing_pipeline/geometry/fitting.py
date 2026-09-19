"""§4.3 / 5a — Taubin circle and TLS line. Residual is confidence.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Many producers may propose a seed. This module is the only place a centre,
radius, or line is stored. Residual is RMS geometric distance in pixels —
that number is the confidence the engine will later argmax on.

Chernov's Taubin SVD (not Kåsa): incomplete arcs stay unbiased. Collinear
points and n<3 are the empty set, never a huge radius.
"""
from __future__ import annotations

import numpy as np


def _empty_circle(_pts=None):
    return {"kind": "circle", "ok": False, "residual": np.inf}


def _empty_line(_pts=None):
    return {"kind": "line", "ok": False, "residual": np.inf}


def _failed_algebra(*_args):
    return _empty_circle()


def _emit_circle(a, b, c, rad_sq, centroid, pts):
    center = centroid + np.array((-b / (2.0 * a), -c / (2.0 * a)))
    radius = float(np.sqrt(rad_sq) / abs(2.0 * a))
    dist = np.linalg.norm(pts - center, axis=1)
    residual = float(np.sqrt(np.mean((dist - radius) ** 2)))
    return {
        "kind": "circle",
        "ok": True,
        "center": center,
        "radius": radius,
        "residual": residual,
    }


_RADIUS = {True: _emit_circle, False: _failed_algebra}


def _circle_from_algebra(a, b, c, zmean, centroid, pts):
    d = -zmean * a
    rad_sq = b * b + c * c - 4.0 * a * d
    return _RADIUS[rad_sq > 0.0](a, b, c, rad_sq, centroid, pts)


_ALGEBRA = {True: _circle_from_algebra, False: _failed_algebra}


def _taubin_scaled(xy, z, zmean, centroid, pts):
    scale = 2.0 * np.sqrt(zmean)
    z0 = (z - zmean) / scale
    _u, _s, vt = np.linalg.svd(np.column_stack((z0, xy)), full_matrices=False)
    a_row = vt[-1]
    a = a_row[0] / scale
    return _ALGEBRA[abs(a) > 1e-12](a, a_row[1], a_row[2], zmean, centroid, pts)


def _no_scale(*_args):
    return _empty_circle()


_SCALED = {True: _taubin_scaled, False: _no_scale}


def _taubin(pts):
    centroid = pts.mean(axis=0)
    xy = pts - centroid
    z = np.einsum("ij,ij->i", xy, xy)
    zmean = float(z.mean())
    return _SCALED[zmean > 0.0](xy, z, zmean, centroid, pts)


_CIRCLE = {True: _taubin, False: _empty_circle}


def circle(points):
    pts = np.asarray(points, dtype=float)
    return _CIRCLE[(pts.ndim == 2) and (pts.shape[0] >= 3) and (pts.shape[1] == 2)](pts)


def _tls(pts):
    centroid = pts.mean(axis=0)
    centered = pts - centroid
    _u, _s, vh = np.linalg.svd(centered, full_matrices=False)
    normal = vh[-1]
    residual = float(np.sqrt(np.mean(np.square(centered @ normal))))
    return {
        "kind": "line",
        "ok": True,
        "point": centroid,
        "direction": vh[0],
        "normal": normal,
        "residual": residual,
    }


_LINE = {True: _tls, False: _empty_line}


def line(points):
    pts = np.asarray(points, dtype=float)
    return _LINE[(pts.ndim == 2) and (pts.shape[0] >= 2) and (pts.shape[1] == 2)](pts)


FITS = {
    "circle": circle,
    "line": line,
}


def fit(kind: str, points):
    return FITS[kind](points)
