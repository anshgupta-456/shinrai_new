"""Wire §3.2's full-resolution callout re-read into Pipeline A — gated.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

``engineering_parser.dimensions.parse_dimensions_with_callout_reread`` has existed since
the plan's §3.2 landed, network-free by design: it takes a ``reader`` and a page size and
does the selection and the merge. Nothing ever handed it a reader. This does — the same
OCR service the direct-read rescue path already talks to, one crop at a time, from the
page the pipeline rendered — and swaps the page's dimensions for the merged list.

Region bboxes arrive in the ingest's canonical unit (PDF points) while the rendered
page is pixels; ``units_per_px`` converts, the same way ``dimension_binding`` does.

DEFAULT OFF (``FACTORY_CALLOUT_REREAD=1``): each crop is a network round trip and the
§3.2 gate (≥ 70 % on the 50-crop val set) has not been run against this build. A
missing OCR URL, an unreadable page, or a failing service is a note, never a failure —
the whole-sheet read the pipeline already had is kept untouched.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import Any, Callable

import httpx

from rescue_log import note_rescue_failure

from engineering_parser import DrawingParseResult
from engineering_parser.callout_ocr import CalloutCrop
from engineering_parser.dimensions import parse_dimensions_with_callout_reread
from factory_ocr import DIRECT_OCR_LANGUAGE, DIRECT_OCR_ORIENTATIONS, DIRECT_OCR_URL

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]

_PAGE_SPLIT = re.compile(r"<PAGE>\s*", re.IGNORECASE)


def callout_reread_enabled() -> bool:
    from factory_kernel.switches import switch_on

    return switch_on("FACTORY_CALLOUT_REREAD", default=False)


def ocr_crop_reader(
    page: Path,
    *,
    url: str | None = None,
    language: str | None = None,
    orientations: str | None = None,
    timeout: float = 30.0,
) -> Callable[[CalloutCrop], str] | None:
    """A reader over ``page``'s pixels for ``read_callouts``; ``None`` without an OCR URL."""
    base = (url if url is not None else DIRECT_OCR_URL).strip().rstrip("/")
    if not base or Image is None:
        return None
    endpoint = base if base.endswith("/ocr") else base + "/ocr"
    try:
        image = Image.open(page).convert("RGB")
    except Exception as exc:  # noqa: BLE001 — no reader is better than a broken one,
        # but a page this lane cannot open is worth one line, not none.
        note_rescue_failure("callout_reread", str(page), exc)
        return None

    def read(crop: CalloutCrop) -> str:
        try:
            buf = io.BytesIO()
            image.crop(crop.box).save(buf, format="PNG")
            form = {"language": language or DIRECT_OCR_LANGUAGE}
            orient = DIRECT_OCR_ORIENTATIONS if orientations is None else orientations
            if orient:
                form["orientations"] = orient
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    endpoint,
                    data=form,
                    files={"file": (f"{crop.region_id}.png", buf.getvalue(), "image/png")},
                )
            if resp.status_code >= 400:
                return ""
            items = resp.json().get("results") or []
            return "\n".join(str(i.get("text") or "") for i in items if i.get("text"))
        except Exception as exc:  # noqa: BLE001 — one crop's failure is one crop's silence
            note_rescue_failure("callout_reread", endpoint, exc)
            return ""

    return read


def regions_in_pixels(regions: list[dict[str, Any]], units_per_px: float) -> list[dict[str, Any]]:
    """Copies of ``regions`` with bboxes in page pixels (``crop_box`` expects pixels)."""
    scale = 1.0 / units_per_px if units_per_px > 0 else 1.0
    out: list[dict[str, Any]] = []
    for region in regions or []:
        if not isinstance(region, dict):
            continue
        bbox = region.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            px = [float(v) * scale for v in bbox[:4]]
        except (TypeError, ValueError):
            continue
        out.append({**region, "bbox": px})
    return out


def _first_page_text(ocr_text: str) -> str:
    parts = _PAGE_SPLIT.split(ocr_text or "")
    if parts and not parts[0].strip() and len(parts) > 1:
        parts = parts[1:]
    return parts[0] if parts else ""


def apply_callout_reread(
    parse: DrawingParseResult,
    *,
    page: Path,
    regions: list[dict[str, Any]],
    ocr_text: str,
    units_per_px: float = 1.0,
    reader: Callable[[CalloutCrop], str] | None = None,
) -> list[str]:
    """Re-read page 1's unresolved callouts and replace its dimensions in ``parse``.

    Returns notes. Mutates ``parse.dimensions`` only on success; any failure leaves the
    whole-sheet read exactly as it was.
    """
    if not regions:
        return ["reread_no_regions"]
    if Image is None:
        return ["reread_pil_unavailable"]
    reader = reader or ocr_crop_reader(page)
    if reader is None:
        return ["reread_no_ocr_url"]
    try:
        with Image.open(page) as im:
            page_w, page_h = im.size
    except Exception:  # noqa: BLE001
        return ["reread_page_unreadable"]

    page_regions = [
        r for r in regions
        if isinstance(r, dict) and int(r.get("page") or r.get("page_number") or 1) == 1
    ]
    px_regions = regions_in_pixels(page_regions, units_per_px)
    if not px_regions:
        return ["reread_no_page1_regions"]
    try:
        dims, notes = parse_dimensions_with_callout_reread(
            _first_page_text(ocr_text), px_regions,
            page_width=page_w, page_height=page_h, reader=reader,
        )
    except Exception as exc:  # noqa: BLE001 — the rescue never costs the read it rescues
        return [f"reread_failed:{type(exc).__name__}"]
    for d in dims:
        d.page = 1
        d.view_id = d.view_id or "page-1"
    before = sum(1 for d in parse.dimensions if d.page == 1)
    parse.dimensions = [*dims, *[d for d in parse.dimensions if d.page != 1]]
    return [f"reread_dims={len(dims)}", f"reread_before={before}", *notes]
