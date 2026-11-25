"""The drawing's own ink, in the shape ``reproject.score_views`` wants to compare against.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS EXISTS (§6 / §10, STL-RESCORE-2026-09-04). The re-projection check was complete,
tested, and never wired: ``score_views`` needs a boolean mask of the page's ink per view,
"already fitted to their own ink bounds", and nothing in the tree produced one. So
``verify_report.reprojection`` was ``null`` on every one of the five re-scored jobs, and a
a plate sailed through every numeric gate on a drawing of a 495 x 660 part. A
silhouette comparison would have refused it at any threshold — the aspect is wrong.

WHAT THIS DOES, and the one deliberate limit. ``geometry_cv.detect_part_outline`` already
finds the largest closed non-frame contour on the page as a normalised polygon. That
polygon is wrapped as a ``Silhouette`` and pushed through ``reproject.rasterize`` — the
SAME fitting the model's projection gets, centred and scaled by the larger span, aspect
preserved — so the two masks are comparable by construction rather than by two agreeing
implementations. Only the FRONT view is produced. ``view_segment`` refuses, on purpose,
to say which of the other regions is top and which is side (first- and third-angle put
them on opposite sides and the sheet does not always say), and ``score_views`` treats a
mis-named view as a hard failure, not a skip. One honest view beats three guessed ones.

TRUST. The mask is pixels, deterministically thresholded — no model touches it. It is
compared against the solid, never used to build one; a mismatch is evidence that
something upstream is wrong, not a correction.

NO MASK IS NOT A FAIL. When OpenCV is absent, the page cannot be read, or no outline
survives the frame/noise rejection, every function here returns ``None``, and the caller
passes ``reprojection=None`` to verify — "not checked", which the readiness gate can tell
from "checked and matched". An EMPTY report would read as a failure (``ReprojectionReport.ok``
is False for no scores, by design), which is the trap this file exists to keep callers out
of.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Callable

from factory_kernel.ir import SketchIR
from factory_kernel.reproject import (
    ReprojectionReport,
    Silhouette,
    mask_iou,
    project,
    rasterize,
    score_views,
)
from factory_kernel.resolve import resolve

MASK_SIZE = int(os.environ.get("FACTORY_REPROJECTION_MASK_SIZE", "96"))

Mask = list[list[bool]]


def _sidecar_mask(image_path: str, size: int) -> Mask | None:
    """The EXACT outline a vector PDF left beside the rendered page (``vector_pdf``),
    in the same handedness the raster branch below produces. The sidecar's polygon is
    normalised, so it is un-normalised by the page's point size — the fit is
    scale-invariant, and points preserve the part's aspect the way pixels do."""
    from vector_pdf import read_outline_sidecar

    data = read_outline_sidecar(Path(image_path))
    if not data:
        return None
    try:
        page_w, page_h = (float(v) for v in data.get("page_pt") or (1.0, 1.0))
        pts = [(float(x) * page_w, -float(y) * page_h) for x, y in data["polygon"]]
    except (TypeError, ValueError):
        return None
    if len(pts) < 3 or page_w <= 0 or page_h <= 0:
        return None
    return rasterize(Silhouette(view="front", outer=pts), size=size)


def _front_mask_uncached(image_path: str, size: int, expect_aspect: float | None = None) -> Mask | None:
    exact = _sidecar_mask(image_path, size)
    if exact is not None:
        return exact

    from engineering_parser.geometry_cv import detect_part_outline

    outline = None
    if expect_aspect:
        # ASK FOR THE CONTOUR THAT HAS THE SHAPE OF WHAT WAS BUILT. Unhinted, the detector
        # returns the largest survivor, and on a dimensioned sheet that is the cluster the
        # morphological close makes of the part plus its dimension and extension lines.
        # Observed on a customer sheet: a correct plate scored a poor front
        # IoU against a many-cornered cluster, and `reprojection_mismatch`
        # (an error once the gate is hard) was raised on the right model. A wrong solid is
        # still caught: when the page holds no contour with ITS aspect this falls through
        # to the unhinted read below, exactly as before.
        outline, _rejected, _notes = detect_part_outline(
            Path(image_path), expect_aspect=expect_aspect
        )
        if outline is not None and len(outline.points) < 3:
            outline = None
    if outline is None:
        outline, _rejected, _notes = detect_part_outline(Path(image_path))
    if outline is None or len(outline.points) < 3:
        return None
    # `points` are normalised by page WIDTH and HEIGHT separately, so on a 1600 x 1200
    # page a 495 x 660 part reads as 0.31 x 0.55 — the page's aspect distorts the
    # part's, and a silhouette check is a check of exactly that aspect. Recover the
    # per-axis scale from the two bboxes the detector already computed (pixels over
    # normalised) rather than reading the image a second time.
    bx0, by0, bx1, by1 = outline.bbox
    px0, py0, px1, py1 = outline.px_bbox
    if bx1 - bx0 <= 0 or by1 - by0 <= 0:
        return None
    sx = (px1 - px0) / (bx1 - bx0)
    sy = (py1 - py0) / (by1 - by0)
    # Page polygons are image coordinates (y grows DOWN); the model's projection is
    # y-up. Flip once here so both sides of the comparison share a handedness — the
    # fit is translation-invariant, so only the orientation matters, and getting it
    # backwards mirrors every asymmetric part into a false mismatch.
    pts = [(float(x) * sx, -float(y) * sy) for x, y in outline.points]
    return rasterize(Silhouette(view="front", outer=pts), size=size)


@lru_cache(maxsize=64)
def _front_mask_cached(image_path: str, mtime_ns: int, size: int, aspect_key: float | None = None) -> Mask | None:
    return _front_mask_uncached(image_path, size, aspect_key)


def front_mask_from_page(
    image_path: Path | None, *, size: int = MASK_SIZE, expect_aspect: float | None = None
) -> Mask | None:
    """The page's part outline as a fitted boolean mask, or ``None`` if it cannot be read.

    Cached per (path, mtime): one job asks for this from several verify sites and the
    resolver's scorer, and the CV pass is the expensive part.
    """
    if image_path is None:
        return None
    try:
        p = Path(image_path)
        if not p.is_file():
            return None
        key = round(float(expect_aspect), 2) if expect_aspect and expect_aspect > 0 else None
        return _front_mask_cached(str(p), p.stat().st_mtime_ns, size, key)
    except Exception:  # noqa: BLE001 — a mask we cannot build is "not checked"
        return None


def score_front(ir: SketchIR, mask: Mask) -> float:
    """IoU of the resolved solid's front silhouette against the page mask."""
    model = resolve(ir)
    silhouette = project(model, "front")
    if silhouette is None:
        return 0.0
    return mask_iou(rasterize(silhouette, size=len(mask)), mask)


def reprojection_report(ir: SketchIR, image_path: Path | None) -> ReprojectionReport | None:
    """The §6 report for verify, or ``None`` when the page yields no mask.

    ``None`` too for a JOINED document: its solid is the parts laid side by side, which no single
    outline on any page is the view of, so scoring it against one measures the layout (front IoU 0.05
    on a correct three-part sheet) and not the shape. Each part is checked when it is read alone.
    """
    meta = ir.metadata if isinstance(getattr(ir, "metadata", None), dict) else {}
    if meta.get("keep_all_bodies") or len(meta.get("pages_modelled") or []) >= 2:
        return None
    try:
        model = resolve(ir)
        sil = project(model, "front")
        dims = tuple(sil.principal_dims) if sil is not None else (0.0, 0.0)
        aspect = (dims[0] / dims[1]) if dims[0] > 0 and dims[1] > 0 else None
    except Exception:  # noqa: BLE001 — no hint is the old behaviour, not a failure
        model, aspect = None, None
    mask = front_mask_from_page(image_path, expect_aspect=aspect)
    if mask is None:
        return None
    try:
        return score_views(model if model is not None else resolve(ir), {"front": mask})
    except Exception:  # noqa: BLE001 — an unprojectable model is reported, not raised
        return None


def edge_scorer_enabled() -> bool:
    """Whether the RESOLVER may consult the ink (``FACTORY_EDGE_SCORER=1``).

    Off by default, deliberately, and separately from the verify-side report which is
    always produced. The report only describes; the scorer changes STORED plate sizes
    through ``materialize_dimensions``. On the measured corpus the CV outline of one
    drawing was 13-cornered at aspect 0.83 against a true 0.75 — a mask of that quality
    must earn the right to overrule a deterministic rule, and the way it earns it is
    the re-score with this on and off, not a default.
    """
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_EDGE_SCORER", default=False)


def edge_scorer_for(image_path: Path | None) -> Callable[[SketchIR], float] | None:
    """The scorer the commit points pass to ``materialize_dimensions``, or ``None``."""
    return build_view_scorer(image_path) if edge_scorer_enabled() else None


def build_view_scorer(image_path: Path | None) -> Callable[[SketchIR], float] | None:
    """A scorer for ``resolve(view_scorer=...)``: higher is a better match to the ink.

    ``None`` when there is no mask, so the resolver stays exactly as deterministic as it
    was. The scorer resolves its candidate WITHOUT a scorer of its own — the seam is
    consulted while an edge is being chosen, and the candidate's other edges are taken
    as they stand.
    """
    mask = front_mask_from_page(image_path)
    if mask is None:
        return None

    def scorer(candidate: SketchIR) -> float:
        return score_front(candidate, mask)

    return scorer
