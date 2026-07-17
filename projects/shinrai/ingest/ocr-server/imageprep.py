"""Engine-free image preparation for the OCR detector.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Sibling of ``formatting.py``: that module owns the engine-free mapping of
PaddleOCR's OUTPUT to OCR_API_SPEC; this one owns the engine-free preparation
of its INPUT. Both stay importable without paddle/numpy so the contract is
testable on the Mac (tests/test_ocr_server_contract.py) rather than only
verifiable by rebuilding the image.
"""
from __future__ import annotations

import logging

import PIL.Image

logger = logging.getLogger("shinrai-ocr")


def fit_for_detector(
    image: PIL.Image.Image,
    *,
    min_side: int,
    max_side: int,
    max_pixels: int | None = None,
) -> tuple[PIL.Image.Image, tuple[float, float]]:
    """Upscale an under-resolved page so its long side reaches ``min_side``.

    *** OFF BY DEFAULT (SHINRAI_OCR_MIN_SIDE=0) — MEASURED, NOT JUSTIFIED. ***
    The 53%->83% recall lift below is a COMPONENT number and it does not
    survive contact with the pipeline. A/B on 72 drawings, floor 1440 vs off:

        dims recall   0.820 vs 0.818   (+0.002 — ZERO extra correct dims)
        dims fp       132   vs 85      (+47 extra FALSE dims)
        hole_count    75.0% vs 77.8%
        macro_f1      81.8% vs 84.5%
        geometry_ok   26/72 vs 26/71   (the SAME 26 correct drawings)

    The pipeline does not source dimensions from raw OCR text — the EUD/VLM
    does; extra reads only add duplicate ``dimensions[]`` records, which the
    scorer counts as false positives. It is also a no-op on real inputs (a
    300dpi A4 is 2480x3508, already above any sane floor), so it would only
    ever fire on the mis-rendered 960x720 synthetic corpus. Kept as a knob for
    a genuinely low-resolution corpus; **enable only on an end-to-end A/B,
    never on a text-recall number alone.** Full account: report §19.

    Returns ``(image, (sx, sy))`` — the factors ACTUALLY APPLIED per axis
    (``(1.0, 1.0)`` when the page was left alone). **The caller MUST pass those
    to ``rescale_items``** — PaddleOCR reports coordinates in the space of the
    array it was handed, but OCR_API_SPEC bboxes are in the space of the image
    the CALLER sent. Upscaling without rescaling back inflates every bbox by
    the scale factor and silently corrupts the bbox TRUST spine (the citation
    rectangle no longer lands on the source). That is why this returns a tuple
    rather than a bare image: the coordinate debt is impossible to miss.

    ``sx`` and ``sy`` are reported SEPARATELY and are not always equal: the new
    width and height are rounded to whole pixels independently, so the achieved
    scales diverge on awkward aspect ratios (3x1000 at floor 1440 -> 4x1440:
    sx=1.333, sy=1.44). Inverting both axes by a single scalar skews every y
    coordinate — the same class of silent bbox corruption this function exists
    to prevent, so the asymmetry is surfaced rather than averaged away.

    ``det_limit_side_len`` is a DOWNSCALE CAP only: PaddleOCR's
    DetResizeForTest with ``limit_type="max"`` computes ``ratio=1.0`` whenever
    ``max(h, w) <= limit``, so an under-resolved page reaches the detector at
    native size. A 960x720 CAD drawing puts a "Ø120" callout at ~12px tall and
    the reads corrupt characteristically: Ø120 -> "20 mm" / "1 2D mm"
    (measured 2026-07-17). The cap needs a matching FLOOR.

    Measured on 24 synthetic drawings / 77 golden numbers — verbatim number
    recall vs the resulting long side:

        960px (native) 53% | 1440px 83% | 1920px 78% | 2400px 81% | 2880px 83%

    The curve SATURATES at 1440: 3x costs 4x the pixels for the same recall,
    and over-upscaling regresses thin-line families (wide_02: 3/3 -> 1/3 at
    2x) as LANCZOS rings on hairline geometry. 1440 is the knee, not the max.

    TRUST-safe: deterministic LANCZOS resampling (the filter that measurement
    used) adds no text and no hallucination surface — it only stops the
    detector from seeing 12px glyphs. Never downscales; ``det_limit_side_len``
    keeps that job, so pages already at/above the floor are returned
    untouched and the dense-JP 300dpi scans the 2880 cap was tuned for are
    bit-identical to before.

    Note this fixes UNDER-RESOLUTION only. A lost decimal point (t=3.2 ->
    "32") is scale-invariant and is NOT an OCR problem to solve — inserting a
    decimal the engine did not read would be fabrication. That belongs to the
    kernel's plausibility layer (merge.harvest_sheet_thickness /
    sanitize_plate_extrude), which has the domain knowledge to know a 32mm
    "sheet" is not a sheet.
    """
    floor = min(min_side, max_side)
    long_side = max(image.width, image.height)
    if floor <= 0 or long_side <= 0 or long_side >= floor:
        return image, (1.0, 1.0)
    scale = floor / long_side
    w = max(1, round(image.width * scale))
    h = max(1, round(image.height * scale))
    ceiling = PIL.Image.MAX_IMAGE_PIXELS if max_pixels is None else max_pixels
    if ceiling and w * h > ceiling:
        # fail-soft: never trade an OCR gain for a decoder OOM
        logger.warning(
            "skipping upscale %dx%d -> %dx%d: over the %d pixel ceiling",
            image.width, image.height, w, h, ceiling,
        )
        return image, (1.0, 1.0)
    logger.info("upscaling %dx%d -> %dx%d for detection", image.width, image.height, w, h)
    # the ACHIEVED per-axis scales, derived from the pixel sizes that were
    # really used — never the requested ratio, which rounding may not honour
    return image.resize((w, h), PIL.Image.LANCZOS), (w / image.width, h / image.height)


def rescale_items(items: list[dict], scale: tuple[float, float]) -> list[dict]:
    """Map OCR_API_SPEC items from detector space back to CALLER space.

    The inverse of the upscale ``fit_for_detector`` applied. Without this the
    bboxes describe a page the caller never sent — OCR_API_SPEC coordinates are
    in the input image's pixel space, and the bbox IS the TRUST primitive
    (click a citation -> highlight that rectangle on the source). Mutates and
    returns the items in place; they are freshly built by format_paddle2_page.

    ``scale`` is the ``(sx, sy)`` pair from ``fit_for_detector``. x and y are
    inverted independently: bbox is ``[x1, y1, x2, y2]``, so applying one
    factor to all four members skews y whenever the axes rounded differently.
    """
    sx, sy = scale
    if not items or sx <= 0 or sy <= 0 or (sx == 1.0 and sy == 1.0):
        return items
    for item in items:
        bbox = item.get("bbox")
        if bbox:
            x1, y1, x2, y2 = bbox
            item["bbox"] = [x1 / sx, y1 / sy, x2 / sx, y2 / sy]
        polygon = item.get("polygon")
        if polygon:
            item["polygon"] = [[x / sx, y / sy] for x, y in polygon]
    return items
