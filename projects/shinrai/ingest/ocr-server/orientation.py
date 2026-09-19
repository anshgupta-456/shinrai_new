"""Multi-orientation detection for the OCR server.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Third sibling of ``formatting.py`` (engine OUTPUT) and ``imageprep.py`` (engine
INPUT). This one owns the engine-free geometry of reading a page more than once at
different orientations and folding the reads back into ONE coordinate space — the
caller's. Like its siblings it imports no paddle and no numpy, so the mapping is
testable on a laptop instead of only verifiable by rebuilding the image.

WHY THIS EXISTS (CADIMPROVEMENTPLAN20260828 §3.2). Rotated dimension callouts read at
**14 %** (7/50) on the real crop val set. An engineering drawing dimensions its
vertical extents with vertical text — that is not an edge case, it is half of every
sheet — and a detector trained on horizontal textlines finds a rotated callout as a
column of unrelated glyphs, or not at all.

WHY NOT THE ANGLE CLASSIFIER. PaddleOCR's ``use_angle_cls`` is the obvious answer and
it is DEFAULT OFF here for a measured reason recorded in ``server.py``: on some
CPU/OneDNN builds it hard-crashes mid-request (``RuntimeError: could not execute a
primitive``, H200 2026-08-11), and single-page image ingest then fails closed 422. It
also only classifies a line the detector already found — it cannot rescue text the
DETECTOR missed, which is the actual failure at 14 %. Re-running detection on a
rotated page is slower and completely deterministic, and it fixes detection rather
than post-hoc orientation. Both knobs remain available; neither is on by default.

TRUST. Rotation by exact multiples of 90° is a lossless pixel permutation — no
resampling, no interpolation, nothing invented. The inverse mapping below is exact
integer arithmetic, so a bbox recovered from a rotated pass lands on the same source
rectangle it would have from an upright one. That matters more than the recall: the
bbox IS the citation primitive, and a read whose rectangle is off by a rotation is
worse than a read that never happened.
"""
from __future__ import annotations

import logging

import PIL.Image

logger = logging.getLogger("shinrai-ocr")

#: Only exact quarter turns. Anything else resamples, and a resampled page is a page
#: with invented pixels — an interpolation artefact read as a decimal point is exactly
#: the class of fabrication the TRUST law forbids.
VALID_ORIENTATIONS = (0, 90, 180, 270)

_TRANSPOSE = {
    90: PIL.Image.Transpose.ROTATE_90,
    180: PIL.Image.Transpose.ROTATE_180,
    270: PIL.Image.Transpose.ROTATE_270,
}


def parse_orientations(spec: str) -> tuple[int, ...]:
    """``"0,90,270"`` → ``(0, 90, 270)``. Upright is always read, and read first.

    Deliberately total: an unparseable or hostile spec degrades to upright-only rather
    than 400-ing, because a bad env var must not take OCR down for every consumer of
    this server. Unknown angles are dropped with a log line, never rounded to a
    neighbour — a 45 that silently became 90 would be a lie about what was read.
    """
    out: list[int] = [0]
    for chunk in (spec or "").replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            angle = int(chunk) % 360
        except ValueError:
            logger.warning("ignoring unparseable orientation %r", chunk)
            continue
        if angle not in VALID_ORIENTATIONS:
            logger.warning("ignoring orientation %d: only quarter turns are lossless", angle)
            continue
        if angle not in out:
            out.append(angle)
    return tuple(out)


def rotate_ccw(image: PIL.Image.Image, degrees: int) -> PIL.Image.Image:
    """Counter-clockwise quarter turn. ``degrees=0`` returns the image untouched."""
    if degrees == 0:
        return image
    if degrees not in _TRANSPOSE:
        raise ValueError(f"not a quarter turn: {degrees}")
    return image.transpose(_TRANSPOSE[degrees])


def unrotate_point(
    x: float, y: float, degrees: int, *, width: int, height: int
) -> tuple[float, float]:
    """A point in the ROTATED image → the same point in the ORIGINAL.

    ``width``/``height`` are the ORIGINAL page's, not the rotated one's. Passing the
    rotated size here transposes every coordinate and the citation rectangles land on
    the wrong side of the sheet, so the parameters are keyword-only: at a call site,
    ``width=`` next to a variable named for the rotated image is visibly wrong, where
    a third positional argument would not be.
    """
    if degrees == 0:
        return x, y
    if degrees == 90:
        return width - 1 - y, x
    if degrees == 180:
        return width - 1 - x, height - 1 - y
    if degrees == 270:
        return y, height - 1 - x
    raise ValueError(f"not a quarter turn: {degrees}")


def unrotate_items(
    items: list[dict], degrees: int, *, width: int, height: int
) -> list[dict]:
    """Map OCR_API_SPEC items from a rotated pass back into the caller's space.

    Mutates and returns ``items`` (the same contract as ``imageprep.rescale_items``,
    so the two are composable in either order at the call site). Both the polygon and
    the axis-aligned bbox are remapped — a rotated quad's corner ORDER changes, so the
    bbox is recomputed from the mapped polygon rather than rotated as a rectangle,
    which would produce a box with negative width a quarter of the time.
    """
    if degrees == 0:
        return items
    for item in items:
        poly = item.get("polygon")
        if isinstance(poly, list) and poly:
            mapped = [
                list(unrotate_point(p[0], p[1], degrees, width=width, height=height))
                for p in poly
                if isinstance(p, (list, tuple)) and len(p) >= 2
            ]
            if mapped:
                item["polygon"] = mapped
                xs = [p[0] for p in mapped]
                ys = [p[1] for p in mapped]
                item["bbox"] = [min(xs), min(ys), max(xs), max(ys)]
                continue
        bbox = item.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            x0, y0 = unrotate_point(bbox[0], bbox[1], degrees, width=width, height=height)
            x1, y1 = unrotate_point(bbox[2], bbox[3], degrees, width=width, height=height)
            item["bbox"] = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
    return items


def _iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    area_b = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def merge_orientation_reads(
    passes: list[list[dict]], *, iou_threshold: float = 0.5
) -> list[dict]:
    """Fold several orientation passes into one item list, upright pass first.

    A callout that both passes found is ONE callout, not two, so overlapping reads
    collapse and the higher-confidence text wins. A callout only the rotated pass
    found is kept — that is the entire point of the sweep.

    Ties go to the EARLIER pass, which by ``parse_orientations`` is always upright.
    That is not arbitrary: an upright read of horizontal text is the case the detector
    was trained for, so when two passes are equally confident the unrotated one is the
    better prior, and making it deterministic keeps the page's output stable across
    runs (an eval that reorders under an equal-confidence coin flip cannot measure a
    regression).
    """
    merged: list[dict] = []
    for items in passes:
        for item in items:
            bbox = item.get("bbox")
            if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4):
                merged.append(item)
                continue
            hit = None
            for kept in merged:
                kb = kept.get("bbox")
                if isinstance(kb, (list, tuple)) and len(kb) == 4 and _iou(list(bbox), list(kb)) >= iou_threshold:
                    hit = kept
                    break
            if hit is None:
                merged.append(item)
                continue
            if _confidence(item) > _confidence(hit):
                hit.update(item)
    return merged


def _confidence(item: dict) -> float:
    raw = item.get("confidence")
    return float(raw) if isinstance(raw, (int, float)) else 0.0
