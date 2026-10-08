"""render.py — page-image rendering for the bbox TRUST overlay (P9).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Renders ONE page of a PDF (pypdfium2, BSD/Apache) or an image file to PNG so
the FE can draw citation rectangles over the ORIGINAL document. Deterministic,
offline, guarded by the same pixel budget as every other rasterization site.
Returns (png_bytes, page_width_pt, page_height_pt, page_count); coordinates
stay in the top-left-origin point space that coords.py mandates for bboxes,
so scaling a bbox onto the PNG is a pure ratio.

Optional max_edge / jpeg is query-time vision only. Default PNG bytes and
point-space dims stay unchanged for the overlay.
"""
from __future__ import annotations

import io

from shinrai_ingest.guards import GuardRejection, check_pixel_budget

RENDER_DPI = 150
MIN_RENDER_DPI = 72
MAX_RENDER_DPI = 300
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp"}


def _ext_of(filename: str) -> str:
    dot = filename.rfind(".")
    return filename[dot:].lower() if dot >= 0 else ""


def render_page(
    data: bytes,
    filename: str,
    page: int,
    dpi: int | None = None,
    *,
    max_edge: int = 0,
    fmt: str = "png",
    quality: int = 60,
) -> tuple[bytes, float, float, int]:
    """Render 1-based ``page``. 422 on bad input — never crashes."""
    ext = _ext_of(filename)
    if ext in IMAGE_EXTS:
        return _render_image(data, page, max_edge=max_edge, fmt=fmt, quality=quality)
    return _render_pdf(
        data, page, dpi or RENDER_DPI, max_edge=max_edge, fmt=fmt, quality=quality
    )


def _normalize_fmt(fmt: str) -> str:
    f = (fmt or "png").strip().lower()
    if f in ("jpg", "jpeg"):
        return "jpeg"
    return "png"


def _encode_rgb(img, fmt: str, quality: int) -> bytes:
    rgb = img.convert("RGB") if getattr(img, "mode", "RGB") != "RGB" else img
    out = io.BytesIO()
    if _normalize_fmt(fmt) == "jpeg":
        q = max(30, min(90, int(quality)))
        rgb.save(out, format="JPEG", quality=q, optimize=True)
    else:
        rgb.save(out, format="PNG")
    return out.getvalue()


def _fit_edge(img, max_edge: int):
    from PIL import Image

    if max_edge <= 0:
        return img
    cap = max(64, min(2048, int(max_edge)))
    fitted = img.copy()
    fitted.thumbnail((cap, cap), Image.Resampling.LANCZOS)
    return fitted


def _render_image(
    data: bytes, page: int = 1, *, max_edge: int = 0, fmt: str = "png", quality: int = 60
) -> tuple[bytes, float, float, int]:
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise GuardRejection(422, "unreadable image", "画像を読み込めません") from exc
    # A TIFF's frames are pages (a fax is one file of several), the same reading the parser gives it; a GIF's or
    # WebP's frames are animation, so those stay one page.
    count = 1
    if (img.format or "").upper() == "TIFF":
        count = int(getattr(img, "n_frames", 1) or 1)
        if page < 1 or page > count:
            raise GuardRejection(422, f"page out of range (1..{count})", f"ページ範囲外です (1..{count})")
        img.seek(page - 1)
    # image pixel == its own coordinate space; report pixels as "points"
    check_pixel_budget(img.width, img.height, 72.0)
    w, h = float(img.width), float(img.height)
    return _encode_rgb(_fit_edge(img, max_edge), fmt, quality), w, h, count


def _render_pdf(
    data: bytes,
    page: int,
    dpi: int,
    *,
    max_edge: int = 0,
    fmt: str = "png",
    quality: int = 60,
) -> tuple[bytes, float, float, int]:
    import pypdfium2 as pdfium

    try:
        doc = pdfium.PdfDocument(data)
    except Exception as exc:  # noqa: BLE001
        raise GuardRejection(422, "unreadable PDF", "PDF を読み込めません") from exc
    try:
        count = len(doc)
        if page < 1 or page > count:
            raise GuardRejection(
                422, f"page out of range (1..{count})", f"ページ範囲外です (1..{count})"
            )
        p = doc[page - 1]
        w_pt, h_pt = float(p.get_width()), float(p.get_height())
        render_dpi = max(MIN_RENDER_DPI, min(MAX_RENDER_DPI, int(dpi)))
        check_pixel_budget(w_pt, h_pt, render_dpi)
        bitmap = p.render(scale=render_dpi / 72.0)
        pil = bitmap.to_pil()
        return _encode_rgb(_fit_edge(pil, max_edge), fmt, quality), w_pt, h_pt, count
    finally:
        doc.close()
