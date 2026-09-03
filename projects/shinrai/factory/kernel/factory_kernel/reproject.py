"""Rendering the solid back into the views it came from — §6.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE THIRD CAP, and the only one that is a missing CHECK rather than a missing
capability. Nothing in the pipeline ever rendered the produced solid back into
orthographic views and compared them with the source drawing. Verify is text-parity: it
asks whether the numbers in the IR are consistent with the numbers in the OCR. A solid
that is wrong in a way the numbers agree with — a plate where a flange belongs, a hole
pattern on the wrong face, a profile that is the right size and the wrong shape — passes
every one of those gates, and then it is a quote.

So: project the solid, compare the silhouette with the ink in the source view, and score
it. A wrong-but-plausible solid is exactly what a silhouette catches and a number cannot.

DETERMINISTIC, NOT RENDERED. The projection here is computed from the resolved model —
profile extents, extrude height, holes — not obtained by running OpenSCAD or OCC. Three
reasons, in order of importance:

1. It cannot disagree with the geometry. A screenshot of a preview is evidence about the
   PREVIEW; this is derived from the same numbers the STEP is.
2. It runs without a sidecar, so the check is available in unit tests, in the eval
   harness and on a laptop — a gate that only runs where the GPU is is a gate that is
   skipped.
3. It is exact and repeatable. An IoU that drifts with an OpenGL driver version is a
   threshold nobody can set.

The cost is honest and stated: this projects the OUTER envelope and the through-holes,
which is what a silhouette comparison can use. It is not a hidden-line renderer, it does
not know about internal edges, and §9's drawing output — which does need HLR — is the
place for that, not this.

TRUST. The score is evidence, never geometry. Nothing here writes back into the IR.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from factory_kernel.paths import path_points
from factory_kernel.resolve import ResolvedModel

Point = tuple[float, float]
Polygon = list[Point]

#: The three orthographic directions a drawing actually uses.
VIEWS = ("front", "top", "side")

#: Below this the projection and the drawing are not the same part. It is a wrong-part
#: detector, not a tolerance check — the numbers are verify's job, and verify is a far
#: sharper instrument for them.
#:
#: 0.85 is a STARTING POINT chosen against a specific near miss, not a measured value.
#: A circle inscribed in its own bounding square scores pi/4 = 0.785 against that
#: square, and "the flange was read as a plate" is exactly that comparison — so a
#: threshold at 0.70 would have let the wrong-FAMILY mutant through, which is the case
#: this gate exists for. §11's P3 gate asks for >=0.9 on goldens; the gap between 0.85
#: and 0.9 is the room left for real ink, where the source mask carries dimension lines
#: the clean projection does not.
#:
#: CALIBRATE THIS ON THE CORPUS before quoting a pass rate from it. A threshold set
#: from two synthetic shapes is a threshold that has met two shapes.
MIN_VIEW_IOU = float(__import__("os").environ.get("FACTORY_REPROJECTION_MIN_IOU", "0.85"))


@dataclass(frozen=True)
class Silhouette:
    """One orthographic projection: an outer loop and the holes through it."""

    view: str
    outer: Polygon
    holes: list[Polygon] = field(default_factory=list)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.outer]
        ys = [p[1] for p in self.outer]
        return min(xs), min(ys), max(xs), max(ys)

    @property
    def principal_dims(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.bounds
        return x1 - x0, y1 - y0


@dataclass(frozen=True)
class ViewScore:
    """How well one projected view matches the drawing it came from."""

    view: str
    iou: float
    projected_dims: tuple[float, float]
    ok: bool
    note: str = ""


@dataclass
class ReprojectionReport:
    """The §6 evidence, as it lands in ``verify_report.reprojection``."""

    scores: list[ViewScore] = field(default_factory=list)
    available: bool = True
    note: str = ""

    @property
    def ok(self) -> bool:
        """Unscored is not passed.

        A part with no comparable view has NOT been checked, and the readiness gate
        must be able to tell that from a part that was checked and matched. Absence of
        evidence reads as absence here, which is what fail-closed means when the
        evidence is a measurement.
        """
        return bool(self.scores) and all(s.ok for s in self.scores)

    @property
    def min_iou(self) -> float:
        return min((s.iou for s in self.scores), default=0.0)

    def to_dict(self) -> dict:
        return {
            "available": self.available,
            "ok": self.ok,
            "min_iou": round(self.min_iou, 4),
            "note": self.note,
            "views": [
                {
                    "view": s.view,
                    "iou": round(s.iou, 4),
                    "projected_dims": [round(v, 3) for v in s.projected_dims],
                    "ok": s.ok,
                    "note": s.note,
                }
                for s in self.scores
            ],
        }


# ── projection ──────────────────────────────────────────────────────────────


def _profile_outline(model: ResolvedModel, profile_id: str | None) -> Polygon | None:
    """The XY outline of the named profile, as a polygon."""
    if not profile_id:
        return None
    for rect in model.rects:
        if rect.id == profile_id:
            return [
                (rect.x, rect.y),
                (rect.x + rect.width, rect.y),
                (rect.x + rect.width, rect.y + rect.height),
                (rect.x, rect.y + rect.height),
            ]
    for circle in model.circles:
        if circle.id == profile_id:
            r = circle.diameter / 2.0
            return _circle_polygon(circle.cx, circle.cy, r)
    for poly in model.polygons:
        if poly.id == profile_id:
            return [(float(x), float(y)) for x, y in poly.points]
    for path in model.paths:
        if path.id == profile_id:
            return [(float(x), float(y)) for x, y in path.points]
    return None


def _circle_polygon(cx: float, cy: float, r: float, steps: int = 64) -> Polygon:
    return [
        (cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps))
        for i in range(steps)
    ]


def project(model: ResolvedModel, view: str) -> Silhouette | None:
    """The silhouette of the resolved solid, seen along one axis.

    ``front`` looks down -Z at the profile plane; ``top`` and ``side`` are the extruded
    envelope, which for a prismatic part is a rectangle of the profile's span by the
    extrude height. Holes appear in ``front`` only: a through-hole's silhouette from the
    side is hidden by the material around it, and drawing it would be inventing a
    feature into the comparison.
    """
    if view not in VIEWS:
        raise ValueError(f"not an orthographic view: {view!r}")

    if model.revolve_profile:
        return _project_revolve(model, view)

    outline = _profile_outline(model, model.extrude_profile)
    if outline is None or len(outline) < 3:
        return None
    height = float(model.extrude_height or 0.0)
    if height <= 0:
        return None

    xs = [p[0] for p in outline]
    ys = [p[1] for p in outline]
    if view == "front":
        holes = [_circle_polygon(h.cx, h.cy, h.diameter / 2.0) for h in model.holes]
        holes += [
            [
                (c.x, c.y),
                (c.x + c.width, c.y),
                (c.x + c.width, c.y + c.height),
                (c.x, c.y + c.height),
            ]
            for c in model.cutouts
        ]
        return Silhouette(view="front", outer=outline, holes=holes)
    if view == "top":
        return Silhouette(view="top", outer=_rect(min(xs), 0.0, max(xs), height))
    return Silhouette(view="side", outer=_rect(min(ys), 0.0, max(ys), height))


def _project_revolve(model: ResolvedModel, view: str) -> Silhouette | None:
    """A turned part: the half-profile mirrored about its axis.

    Front and side of a body of revolution are the same shape, which is exactly what
    makes the check useful on a shaft — the drawing shows one of them, and a solid that
    is not actually round will not match it.
    """
    half = _profile_outline(model, model.revolve_profile)
    if half is None or len(half) < 3:
        return None
    mirrored = [(-x, y) for x, y in reversed(half)]
    outline = [*half, *mirrored]
    if view == "top":
        radius = max(abs(x) for x, _y in outline)
        return Silhouette(view="top", outer=_circle_polygon(0.0, 0.0, radius))
    return Silhouette(view=view, outer=outline)


def _rect(x0: float, y0: float, x1: float, y1: float) -> Polygon:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# ── rasterisation + comparison ──────────────────────────────────────────────


def rasterize(silhouette: Silhouette, size: int = 96) -> list[list[bool]]:
    """The silhouette as a ``size``×``size`` boolean mask, ASPECT PRESERVED.

    Scanline point-in-polygon rather than a graphics library: no dependency, no driver,
    and a mask that is bit-identical on every machine — which is what lets a threshold
    on the resulting IoU mean the same thing in CI and on the box.

    THE SCALING IS THE WHOLE CHECK, and getting it wrong makes this module useless in a
    way that looks like it is working. Fitting each silhouette to its OWN bounding box
    normalises the aspect ratio away: a 100x60 plate and a 200x30 plate both become a
    filled square and score IoU 1.0 against each other. Both were "a 10 mm plate of
    6000 mm2" to every numeric gate too, so the one signal that distinguished them was
    the one the fit was discarding. (Found exactly that way — the seeded wrong-aspect
    mutant passed.)

    So both axes are scaled by the LARGER span and the shape is centred in the frame.
    That keeps the check scale-invariant, which it must be — the model is in millimetres
    and the source mask is in pixels — while keeping aspect, which is what a wrong-family
    solid gets wrong.
    """
    x0, y0, x1, y1 = silhouette.bounds
    span = max(x1 - x0, y1 - y0, 1e-9)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    left, top = cx - span / 2.0, cy + span / 2.0
    mask = [[False] * size for _ in range(size)]
    for row in range(size):
        # sample at pixel centres, and flip Y so the mask reads like an image
        y = top - (row + 0.5) * span / size
        for col in range(size):
            x = left + (col + 0.5) * span / size
            if not _inside(silhouette.outer, x, y):
                continue
            if any(_inside(hole, x, y) for hole in silhouette.holes):
                continue
            mask[row][col] = True
    return mask


def _inside(polygon: Polygon, x: float, y: float) -> bool:
    """Even-odd ray cast."""
    inside = False
    n = len(polygon)
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            t = (y - y0) / (y1 - y0)
            if x < x0 + t * (x1 - x0):
                inside = not inside
    return inside


def mask_iou(a: list[list[bool]], b: list[list[bool]]) -> float:
    """Intersection over union of two equally-sized masks."""
    if not a or not b or len(a) != len(b) or len(a[0]) != len(b[0]):
        raise ValueError("masks must be the same size to be compared")
    inter = union = 0
    for row_a, row_b in zip(a, b):
        for pa, pb in zip(row_a, row_b):
            if pa and pb:
                inter += 1
            if pa or pb:
                union += 1
    return inter / union if union else 0.0


def score_views(
    model: ResolvedModel,
    source_masks: dict[str, list[list[bool]]],
    *,
    min_iou: float = MIN_VIEW_IOU,
) -> ReprojectionReport:
    """Compare each projected view with the drawing's ink mask for that view.

    ``source_masks`` are boolean masks of the SOURCE view crops, at the same resolution,
    already fitted to their own ink bounds — the caller owns getting them off the page
    (``view_segment`` finds the crops), because this module must not depend on OpenCV.

    A view we cannot project is reported as a view we could not check, never as a pass.
    """
    report = ReprojectionReport()
    if not source_masks:
        report.available = False
        report.note = "no source view masks — the solid was not visually checked"
        return report

    for view, source in source_masks.items():
        silhouette = project(model, view) if view in VIEWS else None
        if silhouette is None:
            report.scores.append(
                ViewScore(view=view, iou=0.0, projected_dims=(0.0, 0.0), ok=False,
                          note="the model could not be projected into this view")
            )
            continue
        size = len(source)
        rendered = rasterize(silhouette, size=size)
        iou = mask_iou(rendered, source)
        report.scores.append(
            ViewScore(
                view=view,
                iou=iou,
                projected_dims=silhouette.principal_dims,
                ok=iou >= min_iou,
                note="" if iou >= min_iou else f"silhouette IoU {iou:.2f} < {min_iou:.2f}",
            )
        )
    return report
