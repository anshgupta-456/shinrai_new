"""Multi-part sheets: locate each ① part on the page and crop the selected one.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. `complex_drawing_2` came back ``multi_part_drawing, no entities``: the catalog knew
there were parts ① and ② from the OCR text, the operator could select one, and the
selection scoped the TEXT — while the vision model, the ink lane and the CV pass all
kept reading the whole sheet, two parts at once. A part is a region of the page before
it is a paragraph of the OCR.

WHAT. The OCR regions position every marker glyph; ``view_segment`` clusters the
page's ink; ``part_catalog.locate_parts`` joins each ink cluster to its nearest marker
and gives every catalog entry a bbox. When a part is selected, ``crop_part`` writes
that region of the rendered page as its own PNG, and ``shift_regions`` moves the OCR
regions into the crop's frame in their own units — so Pipeline A's faces, dimension
lines and holes, the extractor, and the §6 mask all see ONE part. Nothing about how a
single-part sheet is read changes.

WHAT IT IS NOT. Not a second catalog: the labels and excerpts stay text-derived, and a
part whose marker has no ink near it keeps ``bbox: None`` and is read as before. And
never a guess about which part the operator wants — selection stays theirs.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from factory_kernel.part_catalog import locate_parts
from factory_kernel.switches import switch_on

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]

Box = tuple[float, float, float, float]
CROP_MARK = ".partcrop-"


def part_crops_enabled() -> bool:
    return switch_on("FACTORY_PART_CROPS", default=True)


def units_per_px_for(image_path: Path | str) -> float:
    """Region bbox units per rendered pixel (PDF points at the render DPI, else pixels)."""
    if Path(str(image_path)).suffix.lower() != ".pdf":
        return 1.0
    try:
        dpi = float(os.environ.get("FACTORY_SKETCH_RENDER_DPI", "200"))
    except (TypeError, ValueError):
        dpi = 200.0
    return 72.0 / dpi if dpi > 0 else 1.0


def _norm_box(bbox: Any, page_px: tuple[float, float], units_per_px: float) -> Box | None:
    try:
        x0, y0, x1, y1 = (float(v) for v in list(bbox)[:4])
    except (TypeError, ValueError):
        return None
    for scale in ((units_per_px, 1.0) if units_per_px != 1.0 else (1.0,)):
        pw, ph = page_px[0] * scale, page_px[1] * scale
        if pw <= 0 or ph <= 0:
            continue
        box = (x0 / pw, y0 / ph, x1 / pw, y1 / ph)
        if all(-0.02 <= v <= 1.02 for v in box) and box[2] >= box[0] and box[3] >= box[1]:
            return box
    return None


def marker_regions(regions: list[dict[str, Any]], page_px: tuple[float, float], units_per_px: float, *, page: int = 1) -> list[tuple[str, Box]]:
    """Every positioned text region on ``page`` as ``(text, normalised bbox)``."""
    out: list[tuple[str, Box]] = []
    for r in regions or []:
        if not isinstance(r, dict):
            continue
        if int(r.get("page") or r.get("page_number") or 1) != page:
            continue
        text = str(r.get("text") or r.get("content") or "").strip()
        box = _norm_box(r.get("bbox"), page_px, units_per_px)
        if text and box is not None:
            out.append((text, box))
    return out


def locate_catalog_on_page(
    catalog: list[dict[str, Any]],
    page_png: Path,
    regions: list[dict[str, Any]],
    *,
    units_per_px: float = 1.0,
    page: int = 1,
) -> tuple[list[dict[str, Any]], list[str]]:
    """The catalog with a bbox on every part whose marker and ink were found. Never raises."""
    if Image is None or not catalog:
        return catalog, ["part_locate_skipped"]
    try:
        from engineering_parser.view_segment import segment_views

        with Image.open(page_png) as im:
            page_px = (float(im.size[0]), float(im.size[1]))
        markers = marker_regions(regions, page_px, units_per_px, page=page)
        ink, notes = segment_views(page_png)
        located = locate_parts(catalog, markers, [r.bbox for r in ink], page=page)
        found = sum(1 for p in located if p.get("bbox"))
        return located, [f"markers={len(markers)}", *notes, f"parts_located={found}"]
    except Exception as exc:  # noqa: BLE001 — location is a help, never a gate
        return catalog, [f"part_locate_failed:{type(exc).__name__}"]


def crop_part(
    page_png: Path, bbox: Box, *, out_dir: Path | None = None, part_id: str = "part"
) -> tuple[Path, tuple[int, int], tuple[int, int]] | None:
    """Write the part's region of the page as its own PNG. Returns
    ``(crop path, origin px, crop size px)`` or None."""
    if Image is None:
        return None
    try:
        with Image.open(page_png) as im:
            w, h = im.size
            x0, y0 = max(0, int(bbox[0] * w)), max(0, int(bbox[1] * h))
            x1, y1 = min(w, int(bbox[2] * w) + 1), min(h, int(bbox[3] * h) + 1)
            if x1 - x0 < 8 or y1 - y0 < 8:
                return None
            target_dir = out_dir or (Path(page_png).parent / "part-crops")
            target_dir.mkdir(parents=True, exist_ok=True)
            dest = target_dir / f"{Path(page_png).stem}{CROP_MARK}{part_id}.png"
            im.crop((x0, y0, x1, y1)).save(dest, format="PNG")
        return dest, (x0, y0), (x1 - x0, y1 - y0)
    except Exception:  # noqa: BLE001
        return None


def shift_regions(
    regions: list[dict[str, Any]],
    origin_px: tuple[int, int],
    crop_px: tuple[int, int],
    *,
    units_per_px: float = 1.0,
    page: int = 1,
) -> list[dict[str, Any]]:
    """The regions inside the crop, with bboxes moved into the crop's frame in their
    own units (points stay points). Regions on other pages are dropped: the crop IS the
    page now."""
    ox, oy = origin_px[0] * units_per_px, origin_px[1] * units_per_px
    cw, ch = crop_px[0] * units_per_px, crop_px[1] * units_per_px
    out: list[dict[str, Any]] = []
    for r in regions or []:
        if not isinstance(r, dict):
            continue
        if int(r.get("page") or r.get("page_number") or 1) != page:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in list(r.get("bbox") or [])[:4])
        except (TypeError, ValueError):
            continue
        cx, cy = (x0 + x1) / 2.0 - ox, (y0 + y1) / 2.0 - oy
        if not (0 <= cx <= cw and 0 <= cy <= ch):
            continue
        out.append({**r, "page": 1, "bbox": [x0 - ox, y0 - oy, x1 - ox, y1 - oy]})
    return out
