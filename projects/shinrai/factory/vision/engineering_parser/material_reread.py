"""The material gauge, read from the title block at a resolution that can see it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. `normaldrawing_1` states `材 料：3.2t`. The whole-page read never returns `3.2` at ANY
render resolution — measured 2026-09-06 at 200, 300 and 400 dpi — so the plate is emitted
11 mm thick for a 3.2 mm sheet: a 3.4x error on the one dimension that sets material cost.

The number is not unreadable. Cropped to the title block, the same service at 400 dpi
returns `材料` and `3.21`, where the trailing `1` is the `t` of `3.2t`. What the whole-page
pass lacks is not pixels but PROPORTION — a global 400 dpi render made every other pair
WORSE (complex_drawing_1 loses its 660; normaldrawing_1 fails outright at 14612 x 10378),
because the detector sees the same glyphs at the same relative size on a bigger canvas.

So this crops to where the material is already known to be — the region whose text the
whole-page pass read as 材料 / 材質 / MATERIAL — and re-reads that alone, larger.

WHAT IT IS NOT. It does not look for the title block by position: JIS puts it bottom-right,
this corpus puts it top-left, and a hunt by geometry would be a guess. The whole-page read
already found the words; this only looks again at where they are.
"""
from __future__ import annotations

import io
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

from rescue_log import note_rescue_failure

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]
try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]

Box = tuple[int, int, int, int]
CropReader = Callable[[Box, float], str]


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: The words a TITLE BLOCK is made of. Anchoring on the material word alone does not
#: work, and that is the measured point: on normaldrawing_1 the whole-page pass returns
#: the material line as `178：係` — the label and its gauge together, unrecognisable. Its
#: NEIGHBOURS survive (`量：3枚`, `備考`), and they locate the block just as well.
_TITLE_BLOCK_WORD = re.compile(
    r"材\s*料|材\s*質|板\s*厚|数\s*量|量|備\s*考|品\s*名|図\s*番|尺\s*度|"
    r"MATERIAL|MAT'?L|QTY|QUANTITY|SCALE|REMARKS?|TITLE|DRAWN",
    re.IGNORECASE,
)
#: How far around the material word to crop, as a multiple of that region's own size.
#: The gauge sits beside or under the label, not inside its box.
#: Measured: at 6.0 the crop reached (-3513, -635, 5132, 2290) — most of the sheet —
#: and the zoom bought nothing, because the glyphs stayed the same fraction of the
#: image. Tight is the entire point.
PAD_X = _num("FACTORY_MATERIAL_PAD_X", 0.4)
PAD_Y = _num("FACTORY_MATERIAL_PAD_Y", 0.4)
#: Re-read at this multiple of the page's render resolution.
ZOOM = _num("FACTORY_MATERIAL_ZOOM", 4.0)

#: JIS sheet gauges (G 3131 / G 3141 / G 4305 stock). A mill rolls these and not the
#: numbers between them, so a read that lands within a whisker of one IS that one — which
#: is how `3.21`, the `3.2t` whose `t` came back as a `1`, resolves without guessing.
#:
#: The table lives in the kernel now (`factory_kernel.stock_gauge`) because it is used
#: from both sides: here to correct a number that WAS read, and there to choose stock for
#: one that never was. Re-exported so this module's callers are unchanged.
from factory_kernel.stock_gauge import STANDARD_GAUGES  # noqa: E402
#: Snap only this close. 3.21 -> 3.2 is 0.3 %; 3.5 -> 3.2 is 9 % and must NOT snap, because
#: a drawing that says 3.5 means 3.5 and the mill will be asked for it.
SNAP_FRAC = _num("FACTORY_GAUGE_SNAP", 0.04)

_GAUGE = re.compile(r"(\d{1,2}[.,]\d{1,2})", re.IGNORECASE)


def material_reread_enabled() -> bool:
    from factory_kernel.switches import switch_on

    # ON. Measured on the five customer pairs (2026-09-06): 2 correct (easy_drawing_1 8.0,
    # matching its STL exactly; normaldrawing_1 3.2, what the sheet states), 3 abstained
    # because no title block was found, 0 wrong. It never guesses, and it costs one OCR
    # call on a crop.
    return switch_on("FACTORY_MATERIAL_REREAD", default=True)


def snap_to_standard_gauge(value: float) -> tuple[float, bool]:
    """``(gauge, snapped)`` — the nearest stock thickness when one is within SNAP_FRAC."""
    if value <= 0:
        return value, False
    best = min(STANDARD_GAUGES, key=lambda g: abs(g - value))
    if abs(best - value) <= SNAP_FRAC * best:
        return (best, best != value)
    return value, False


def title_block_regions(regions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The regions whose text is title-block furniture — where the gauge lives."""
    out: list[dict[str, Any]] = []
    for region in regions or []:
        if not isinstance(region, dict):
            continue
        text = unicodedata.normalize("NFKC", str(region.get("text") or region.get("content") or ""))
        bbox = region.get("bbox")
        if not _TITLE_BLOCK_WORD.search(text):
            continue
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        out.append(region)
    return out


def gauge_from_text(text: str) -> float | None:
    """The sheet gauge a title-block fragment states, or ``None``.

    The labelled read comes first and is `merge.harvest_sheet_thickness`, the parser this
    product already uses everywhere else — a `t8` or an `SPHC 3.2t` is its job and it does
    it. Measured on easy_drawing_1's title block: `材質 ... Ł8` -> 8.0, which is that
    sheet's true thickness.

    Only when nothing is LABELLED does the snap run, and then it accepts a bare number
    solely if it lands on a stock gauge. That is what recovers normaldrawing_1, whose
    block reads `数 3枚 3,21` — `3,21` is the `3.2t` its `t` and decimal point did not
    survive, and 3.2 is stock while the `3` of `3枚` (three pieces) is not: nearest stock
    is 3.2, which is 6.7 % away and outside the snap. The tolerance is doing real work
    here, not rounding.
    """
    from factory_kernel.merge import harvest_sheet_thickness

    cleaned = unicodedata.normalize("NFKC", str(text or "")).replace(",", ".")
    labelled = harvest_sheet_thickness(cleaned)
    if labelled is not None:
        return float(labelled)
    # DECIMAL bare numbers only. A gauge written without its `t` is written 3.2 or 1.6 or
    # 4.5; an unlabelled INTEGER in a title block is a count, and reading one as a gauge is
    # how an earlier cut of this returned 1.0 for easy_drawing_1's `No1` and 4.0 for a
    # stray `4` on normaldrawing_1. That is the same unlabelled-pattern error this file
    # exists to avoid, so the fallback declines integers outright.
    best: float | None = None
    for m in _GAUGE.finditer(cleaned):
        try:
            value = float(m.group(1))
        except (TypeError, ValueError):
            continue
        snapped, _did = snap_to_standard_gauge(value)
        if snapped not in STANDARD_GAUGES:
            continue
        if 0.5 <= snapped <= 40.0 and (best is None or snapped < best):
            best = snapped
    return best


def reread_material_gauge(
    regions: list[dict[str, Any]], reader: CropReader | None
) -> tuple[float | None, list[str]]:
    """The gauge from a zoomed re-read of the title block. ``(None, notes)`` if unread."""
    if reader is None:
        return None, ["no_reader"]
    targets = title_block_regions(regions)
    if not targets:
        return None, ["no_title_block"]
    notes = [f"title_block_regions={len(targets)}"]
    # The block is a CLUSTER, and the line that carries the gauge is the one the page-level
    # pass could not read — so crop what the anchors surround rather than each anchor.
    xs0 = min(float(r["bbox"][0]) for r in targets)
    ys0 = min(float(r["bbox"][1]) for r in targets)
    xs1 = max(float(r["bbox"][2]) for r in targets)
    ys1 = max(float(r["bbox"][3]) for r in targets)
    w, h = max(1.0, xs1 - xs0), max(1.0, ys1 - ys0)
    box = (
        int(xs0 - PAD_X * w), int(ys0 - PAD_Y * h),
        int(xs1 + PAD_X * w), int(ys1 + PAD_Y * h),
    )
    try:
        text = reader(box, ZOOM)
    except Exception:  # noqa: BLE001 — a re-read never costs the job
        return None, [*notes, "reader_failed"]
    gauge = gauge_from_text(text)
    if gauge is None:
        return None, [*notes, "no_gauge"]
    notes.append(f"gauge={gauge:g}")
    return gauge, notes


def zoomed_crop_reader(
    page: Path, *, url: str | None = None, language: str | None = None, timeout: float = 60.0
) -> CropReader | None:
    """Read one box of ``page`` enlarged by a zoom factor. ``None`` without an endpoint."""
    from callout_reread import DIRECT_OCR_LANGUAGE, DIRECT_OCR_URL

    base = (url if url is not None else DIRECT_OCR_URL).strip().rstrip("/")
    if not base or Image is None or httpx is None:
        return None
    endpoint = base if base.endswith("/ocr") else base + "/ocr"
    try:
        image = Image.open(page).convert("L")
    except Exception as exc:  # noqa: BLE001 — no reader is better than a broken one,
        # but a page this lane cannot open is worth one line, not none.
        note_rescue_failure("material_reread", str(page), exc)
        return None
    width, height = image.size

    def read(box: Box, zoom: float) -> str:
        try:
            x0, y0, x1, y1 = box
            crop = image.crop((max(0, x0), max(0, y0), min(width, x1), min(height, y1)))
            if crop.width < 8 or crop.height < 8:
                return ""
            if zoom and zoom > 1:
                crop = crop.resize(
                    (int(crop.width * zoom), int(crop.height * zoom)), Image.LANCZOS
                )
            buf = io.BytesIO()
            crop.save(buf, format="PNG")
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    endpoint,
                    data={"language": language or DIRECT_OCR_LANGUAGE,
                          "orientations": "0,90,270"},
                    files={"file": ("m.png", buf.getvalue(), "image/png")},
                )
            if resp.status_code >= 400:
                return ""
            items = resp.json().get("results") or []
            return " ".join(str(i.get("text") or "") for i in items)
        except Exception as exc:  # noqa: BLE001
            note_rescue_failure("material_reread", endpoint, exc)
            return ""

    return read
