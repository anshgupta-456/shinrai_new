"""make_scanned_pdfs.py — build the OCR test corpus: multi-page, IMAGE-ONLY
(scanned-style) PDFs that FORCE the SHINRAI ingest OCR lane to fire.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Why this exists
---------------
The stock evaluation framework excludes OCR "by design". This module closes
that gap for the CORPORATE eval: it produces big (20-30 page) PDFs whose pages
are rasterized images with NO embedded text layer. When ingested, the sidecar's
density gate (< ~50 chars/page of extractable text) routes them through OCR
(PaddleOCR / the BE hybrid OCR lane), so the eval measures the REAL scanned-doc
path end-to-end (OCR -> chunk -> embed -> retrieve -> answer).

Two sources (config: datasets.scanned_docs.source):
  * synthetic  — render public-domain text (Project Gutenberg, downloaded once
                 and cached; fail-soft to bundled sample text) into image pages,
                 with an embedded matplotlib figure on some pages. Reproducible,
                 offline after first fetch, and guaranteed image-only.
  * custom     — REAL scanned PDFs the user drops into
                 datasets_fb/scanned_docs/source/. Born-digital PDFs are
                 rasterized to image-only (needs pypdfium2); already-scanned PDFs
                 are used as-is.

Output: datasets_fb/scanned_docs/documents/<doc_id>.pdf  (the ingest inputs)

This script is a pure local file producer — it makes NO calls to SHINRAI.

Run:  python evaluation/scripts/make_scanned_pdfs.py [--force]
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import textwrap
from pathlib import Path
from typing import Any

from utils import Config, load_config, setup_logging

# Pillow is required for rasterization. matplotlib (already a framework dep)
# supplies both a scalable TrueType font and the embedded figures.
try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
except Exception as exc:  # noqa: BLE001
    print(f"make_scanned_pdfs needs Pillow: pip install Pillow ({exc})", file=sys.stderr)
    raise

_BUNDLED_TEXT = (
    "SHINRAI CORPORATE KNOWLEDGE BASE — SCANNED DOCUMENT OCR EVALUATION FIXTURE. "
    "This page is a rasterized image with no embedded text layer, so the ingestion "
    "pipeline must recognize the characters optically. The quarterly operations "
    "review recorded a fiscal year revenue of 12,345 million yen, a gross margin of "
    "41 percent, and headcount of 1,290 employees across four regional offices. "
    "The board approved a capital expenditure budget of 2,600 million yen for the "
    "next period, prioritizing on-premises infrastructure and document automation. "
    "Risk management flagged supply concentration and currency exposure as the two "
    "principal factors requiring quarterly monitoring by the audit committee. "
)


# ─────────────────────────── font + text helpers ────────────────────────────
def _font(size: int) -> Any:
    """A scalable TrueType font. Uses matplotlib's bundled DejaVuSans so we add
    no new dependency; falls back to PIL's bitmap default if unavailable."""
    try:
        from matplotlib import font_manager  # type: ignore

        path = font_manager.findfont(
            font_manager.FontProperties(family="DejaVu Sans"), fallback_to_default=True
        )
        return ImageFont.truetype(path, size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _fetch_gutenberg(ids: list[int], cache: Path, log) -> list[str]:
    """Download a few Project Gutenberg plain-text books (public domain). Cached
    on disk; any failure is non-fatal (we just use fewer / bundled text)."""
    import requests

    cache.mkdir(parents=True, exist_ok=True)
    texts: list[str] = []
    for gid in ids:
        dst = cache / f"pg{gid}.txt"
        if dst.exists():
            texts.append(dst.read_text(encoding="utf-8", errors="ignore"))
            continue
        for url in (
            f"https://www.gutenberg.org/files/{gid}/{gid}-0.txt",
            f"https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.txt",
        ):
            try:
                r = requests.get(url, timeout=30)
                if r.ok and len(r.text) > 2000:
                    dst.write_text(r.text, encoding="utf-8")
                    texts.append(r.text)
                    log.info("  fetched Gutenberg %s (%d chars)", gid, len(r.text))
                    break
            except Exception as exc:  # noqa: BLE001
                log.debug("  gutenberg %s %s failed: %s", gid, url, exc)
    if not texts:
        log.warning("no Gutenberg text available — using bundled sample text")
        texts = [_BUNDLED_TEXT * 40]
    return texts


def _clean(text: str) -> list[str]:
    """Strip Gutenberg header/footer boilerplate and normalize to paragraphs."""
    start = re.search(r"\*\*\* START OF.*?\*\*\*", text, re.DOTALL)
    end = re.search(r"\*\*\* END OF", text)
    body = text[start.end() : end.start()] if (start and end) else text
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", body)]
    return [p for p in paras if len(p) > 60]


# ─────────────────────────── figure (image) helper ──────────────────────────
def _figure_png(seed: int) -> bytes | None:
    """A small bar chart as PNG bytes (an embedded 'image' on the page, so the
    corpus genuinely mixes text + figures like real scanned reports)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        rng = [(seed * 7 + i * 13) % 90 + 10 for i in range(6)]
        fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=150)
        ax.bar([f"Q{i+1}" for i in range(6)], rng, color="#3b4a8c")
        ax.set_title(f"Figure {seed}: quarterly index", fontsize=9)
        ax.tick_params(labelsize=7)
        buf = io.BytesIO()
        fig.tight_layout()
        fig.savefig(buf, format="png")
        plt.close(fig)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


# ─────────────────────────── page rendering ─────────────────────────────────
def _render_page(
    lines: list[str], page_no: int, total: int, title: str, dpi: int, figure: bytes | None
) -> "Image.Image":
    """Render one white page image with a header, wrapped body text, optional
    figure, and a page footer — then it is saved WITHOUT a text layer."""
    w = int(8.27 * dpi)  # A4 width
    h = int(11.69 * dpi)  # A4 height
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    margin = int(0.8 * dpi)
    body_font = _font(int(dpi * 0.15))
    head_font = _font(int(dpi * 0.19))
    small_font = _font(int(dpi * 0.10))

    d.text((margin, int(margin * 0.5)), title, fill="black", font=head_font)
    d.line([(margin, margin), (w - margin, margin)], fill="black", width=2)

    y = margin + int(dpi * 0.15)
    line_h = int(dpi * 0.24)
    for ln in lines:
        if y > h - margin - line_h:
            break
        d.text((margin, y), ln, fill="black", font=body_font)
        y += line_h

    if figure is not None and y < h - margin - int(dpi * 2.6):
        try:
            fig_img = Image.open(io.BytesIO(figure)).convert("RGB")
            img.paste(fig_img, (margin, y + int(dpi * 0.2)))
        except Exception:  # noqa: BLE001
            pass

    d.text((margin, h - int(margin * 0.7)), f"Page {page_no} of {total}", fill="black", font=small_font)
    return img


def _wrap(paras: list[str], start: int, cols: int, max_lines: int) -> tuple[list[str], int]:
    """Take paragraphs from `start` and wrap to `cols` columns until `max_lines`."""
    out: list[str] = []
    i = start
    while i < len(paras) and len(out) < max_lines:
        for seg in textwrap.wrap(paras[i], cols):
            out.append(seg)
            if len(out) >= max_lines:
                break
        out.append("")
        i += 1
    return out, i


def _build_synthetic(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    n_docs = int(cfg.get("datasets.scanned_docs.n_documents", 6))
    pages = int(cfg.get("datasets.scanned_docs.pages_per_doc", 24))
    dpi = int(cfg.get("datasets.scanned_docs.dpi", 150))
    with_figs = bool(cfg.get("datasets.scanned_docs.with_figures", True))
    ids = list(cfg.get("datasets.scanned_docs.gutenberg_ids", []) or [])

    cache = cfg.path("paths.datasets_dir") / "scanned_docs" / "gutenberg"
    corpora = _fetch_gutenberg(ids, cache, log)
    paras_all = [p for text in corpora for p in _clean(text)]
    if not paras_all:
        paras_all = _clean(_BUNDLED_TEXT * 80)

    cols = max(40, int(dpi * 0.42))
    max_lines = max(20, int(11.69 * dpi / (dpi * 0.24)) - 8)
    built = 0
    para_cursor = 0
    for d_idx in range(n_docs):
        doc_id = f"scan_report_{d_idx + 1:02d}"
        out_pdf = docs_dir / f"{doc_id}.pdf"
        if out_pdf.exists() and not force:
            log.info("  ✓ %s exists (use --force to rebuild)", doc_id)
            built += 1
            continue
        title = f"SHINRAI Scanned Report {d_idx + 1:02d} (OCR fixture)"
        page_imgs: list[Image.Image] = []
        for p in range(1, pages + 1):
            lines, para_cursor = _wrap(paras_all, para_cursor, cols, max_lines)
            if para_cursor >= len(paras_all):
                para_cursor = 0  # wrap around; keeps every page full
            fig = _figure_png(d_idx * 100 + p) if (with_figs and p % 4 == 0) else None
            page_imgs.append(_render_page(lines, p, pages, title, dpi, fig))
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        page_imgs[0].save(
            out_pdf, save_all=True, append_images=page_imgs[1:], resolution=float(dpi)
        )
        log.info("  built %s — %d image pages (%.1f MB)", doc_id, pages, out_pdf.stat().st_size / 1e6)
        built += 1
    return built


def _build_custom(cfg: Config, docs_dir: Path, force: bool, log) -> int:
    """Use REAL scanned PDFs from datasets_fb/scanned_docs/source/. Already-image
    PDFs are copied; text-bearing PDFs are rasterized to image-only so OCR fires."""
    src = cfg.path("paths.datasets_dir") / "scanned_docs" / "source"
    src.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(p for p in src.iterdir() if p.suffix.lower() == ".pdf")
    if not pdfs:
        log.warning("custom source empty — drop scanned PDFs into %s", src)
        return 0
    dpi = int(cfg.get("datasets.scanned_docs.dpi", 150))
    built = 0
    for pdf in pdfs:
        out_pdf = docs_dir / f"{pdf.stem}.pdf"
        if out_pdf.exists() and not force:
            built += 1
            continue
        rasterized = _rasterize_pdf(pdf, out_pdf, dpi, log)
        if not rasterized:
            out_pdf.write_bytes(pdf.read_bytes())  # already image-only → pass through
            log.info("  passthrough %s (could not rasterize; assuming scanned)", pdf.name)
        built += 1
    return built


def _rasterize_pdf(src: Path, dst: Path, dpi: int, log) -> bool:
    """Render each page of a PDF to an image and re-save as an image-only PDF.
    Needs pypdfium2 (optional). Returns False if unavailable."""
    try:
        import pypdfium2 as pdfium  # type: ignore
    except Exception:  # noqa: BLE001
        log.debug("  pypdfium2 not installed — cannot rasterize %s", src.name)
        return False
    try:
        pdf = pdfium.PdfDocument(str(src))
        scale = dpi / 72.0
        imgs = [pdf[i].render(scale=scale).to_pil().convert("RGB") for i in range(len(pdf))]
        if not imgs:
            return False
        imgs[0].save(dst, save_all=True, append_images=imgs[1:], resolution=float(dpi))
        log.info("  rasterized %s — %d pages", src.name, len(imgs))
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("  rasterize %s failed: %s", src.name, exc)
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the scanned-PDF OCR test corpus.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--force", action="store_true", help="rebuild PDFs that already exist")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "make_scanned_pdfs")

    docs_dir = cfg.path("paths.datasets_dir") / "scanned_docs" / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    source = str(cfg.get("datasets.scanned_docs.source", "synthetic")).lower()

    log.info("building scanned corpus (source=%s) → %s", source, docs_dir)
    if source == "custom":
        n = _build_custom(cfg, docs_dir, args.force, log)
    else:
        n = _build_synthetic(cfg, docs_dir, args.force, log)
    log.info("scanned corpus ready: %d document(s) in %s", n, docs_dir)
    if n == 0:
        log.error("no documents produced — check the source configuration")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
