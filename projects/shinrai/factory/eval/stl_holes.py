"""Hole centres and diameters, read from the customer's own solid.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Every hole lane in this pipeline is currently unfalsifiable. Measured 2026-09-06 on
the five customer pairs: Hough finds 0 circles on all of them; `hole_symbols` over-detects
by 3-13x with NO score gap at the true count (0.003 at rank 19 on complex_drawing_1);
`ink_holes` needs a part face that four of five sheets do not have; the `n-φD` counts come
back 0 because the OCR reads a bare `M10` without its handwritten `3-`; and the VLM, which
reads the same sheet's OVERALL extents exactly right, cannot place a hole — asked for a
list it argues with itself and never lands one.

With nothing to measure against, every one of those lanes can only be judged by whether its
output looks plausible, which is how this project has twice built something principled that
did nothing (`vertical_text`, §19-20).

The customer's STL knows where the holes are. On a plate, the facets whose normals are
PERPENDICULAR to the thickness axis are its walls: the outer boundary plus one closed loop
per bore. Cluster those loops, drop the one that is the outline, and what remains is a hole
list — centre and diameter, in millimetres, from the same solid the extent gate already
scores against.

WHAT IT IS NOT. Not a mesh reconstruction, and not valid on a formed part: it assumes a
flat plate, which §21 showed is true of complex_drawing_1 and easy_drawing_1 and false of
the other three. `plate_like()` says which is which rather than leaving a caller to assume.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from stl import mesh

#: A facet is a WALL when its normal is this close to perpendicular to the thickness axis.
WALL_NORMAL_MAX = 0.20
#: Two wall vertices within this fraction of the plate's short side are one bore.
CLUSTER_FRAC = 0.02
#: A bore smaller than this fraction of the short side is a mesh artefact, not a hole.
MIN_BORE_FRAC = 0.004
#: A cluster wider than this fraction of the short side is the outline, not a bore.
MAX_BORE_FRAC = 0.45


@dataclass(frozen=True)
class StlHole:
    """A hole the solid actually has, in millimetres on the plate's own two axes."""

    center: tuple[float, float]
    diameter: float
    facets: int


@dataclass(frozen=True)
class StlHoles:
    holes: list[StlHole]
    plate_wh: tuple[float, float]
    thickness: float
    #: False when the solid is not a flat plate — the hole reading does not apply.
    plate_like: bool
    notes: list[str]


def _cluster(points: np.ndarray, tol: float) -> list[np.ndarray]:
    """Single-link clustering on a small point set, by grid buckets."""
    if len(points) == 0:
        return []
    keys = np.floor(points / max(tol, 1e-6)).astype(np.int64)
    buckets: dict[tuple[int, int], list[int]] = {}
    for i, k in enumerate(map(tuple, keys)):
        buckets.setdefault(k, []).append(i)
    seen: set[tuple[int, int]] = set()
    out: list[np.ndarray] = []
    for key in list(buckets):
        if key in seen:
            continue
        stack, members = [key], []
        seen.add(key)
        while stack:
            kx, ky = stack.pop()
            members.extend(buckets.get((kx, ky), []))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (kx + dx, ky + dy)
                    if nb in buckets and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        if members:
            out.append(points[members])
    return out


def holes_from_stl(path: Path) -> StlHoles:
    """Every bore in a flat-plate STL. Never raises."""
    try:
        m = mesh.Mesh.from_file(str(path))
    except Exception as exc:  # noqa: BLE001
        return StlHoles([], (0.0, 0.0), 0.0, False, [f"unreadable:{type(exc).__name__}"])

    verts = m.vectors.reshape(-1, 3)
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    span = hi - lo
    thin = int(np.argmin(span))
    axes = [i for i in range(3) if i != thin]
    w, h = float(span[axes[0]]), float(span[axes[1]])
    thickness = float(span[thin])
    short = min(w, h)
    notes = [f"thickness_axis={thin}"]

    # A plate's own volume fills most of its bounding box; a formed part's does not, and
    # then "walls perpendicular to the thin axis" describes its bends, not its holes.
    bbox_vol = float(span[0] * span[1] * span[2])
    try:
        vol = abs(float(m.get_mass_properties()[0]))
    except Exception:  # noqa: BLE001
        vol = 0.0
    fill = vol / bbox_vol if bbox_vol > 0 else 0.0
    notes.append(f"bbox_fill={fill:.3f}")
    if fill < 0.5:
        return StlHoles([], (w, h), thickness, False, [*notes, "not_plate_like"])

    norms = np.asarray(m.normals, dtype=float)
    norms /= np.linalg.norm(norms, axis=1, keepdims=True) + 1e-9
    wall = np.abs(norms[:, thin]) < WALL_NORMAL_MAX
    pts = m.vectors[wall].reshape(-1, 3)[:, axes]
    notes.append(f"wall_facets={int(wall.sum())}")

    holes: list[StlHole] = []
    for cluster in _cluster(pts, CLUSTER_FRAC * short):
        cmin, cmax = cluster.min(axis=0), cluster.max(axis=0)
        size = cmax - cmin
        d = float(max(size))
        if d < MIN_BORE_FRAC * short or d > MAX_BORE_FRAC * short:
            continue
        # A bore is round: its two extents agree. A slot or a corner does not.
        if min(size) <= 0 or (max(size) / max(min(size), 1e-6)) > 1.6:
            continue
        c = (cmin + cmax) / 2.0
        holes.append(StlHole(
            center=(float(c[0] - lo[axes[0]]), float(c[1] - lo[axes[1]])),
            diameter=float((size[0] + size[1]) / 2.0),
            facets=len(cluster) // 3,
        ))
    holes.sort(key=lambda x: (round(x.center[1], 1), round(x.center[0], 1)))
    notes.append(f"holes={len(holes)}")
    return StlHoles(holes, (w, h), thickness, True, notes)
