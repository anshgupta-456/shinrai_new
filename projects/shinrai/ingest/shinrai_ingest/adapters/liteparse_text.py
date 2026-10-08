"""LiteParse adapter — the PRIMARY text+bbox+screenshot lane (INGEST-PLAN step 5).

LiteParse TextItems are ALREADY canonical (top-left PDF points, Y-down,
verified live: a page-top title sits at y≈40 on an A4 page) — they pass
through UNCONVERTED; coords.py only validates. Screenshot pixels relate to
points by dpi/72.

OCR doctrine (A11): the built-in Tesseract path is NEVER engaged (first-use
traineddata download = egress). ``ocr_server_url`` is ALWAYS set from
SHINRAI_OCR_URL when present; when it is absent and a PDF looks scanned
(near-zero text density), the parse FAILS CLOSED (OcrUnavailable) — we never
silently ingest an empty scan.

This module is sync — server.py runs it in a threadpool (C3).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import math
from pathlib import Path

from liteparse import LiteParse

from shinrai_ingest import coords
import pypdfium2 as pdfium

from shinrai_ingest.guards import (
    GuardRejection,
    MAX_PAGES,
    PIXEL_BUDGET_PER_PAGE,
    check_page_count,
    check_pixel_budget,
    scrub_nul,
)
from shinrai_ingest.types import LayoutRegion, ParsedDocument, TextSegment

PAGE_JOIN = "\n\n"
# 300 dpi is load-bearing for JA OCR recall: LiteParse renders OCR page
# images at THIS dpi; dense JP at 150 dpi collapses recall (G0 measured the
# same engine at 0.883 on 300-DPI rasters; the first WS eval at 150 dpi got
# 0.293). The pixel-budget guard still bounds hostile pages.
DEFAULT_DPI = float(os.environ.get("SHINRAI_INGEST_DPI", "300"))
# below this average chars/page a text-extracted PDF is treated as a scan
SCAN_DENSITY_CHARS_PER_PAGE = 50
# analytics threshold from G0 (recorded in parser_meta, not a gate)
DENSITY_ANALYTICS_THRESHOLD = 150
MAX_REGIONS = 20_000

_TEXT_EXTENSIONS = frozenset(
    {"txt", "md", "json", "yaml", "yml", "xml", "log", "ini", "conf", "toml"}
)
_SAFE_EXT = re.compile(r"^[a-z0-9]{1,8}$")
_IMAGE_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif"})
# How LiteParse reports an OCR server it could not REACH (refused, timed out, unresolvable): a fact about the
# service, not the page. Anything else under "OCR failed" means the server answered and refused the page.
_OCR_UNREACHABLE_MARKERS = ("error sending request", "connection refused", "timed out", "dns error", "connect error")


def _ocr_unreachable(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "ocr failed" in msg and any(marker in msg for marker in _OCR_UNREACHABLE_MARKERS)
_TESSERACT_FALLBACK = os.environ.get("SHINRAI_TESSERACT_FALLBACK", "0") == "1"
_TESSERACT_LANG = os.environ.get("SHINRAI_TESSERACT_LANG", "eng")
_TESSERACT_TIMEOUT_S = float(os.environ.get("SHINRAI_TESSERACT_TIMEOUT", "20"))


def _strip_html(markup: str) -> str:
    """Visible text from HTML via the stdlib parser (no deps, no execution)."""
    from html.parser import HTMLParser

    class _T(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.parts: list[str] = []
            self._skip = 0

        def handle_starttag(self, tag, attrs):  # noqa: ANN001
            if tag in ("script", "style"):
                self._skip += 1

        def handle_endtag(self, tag):  # noqa: ANN001
            if tag in ("script", "style") and self._skip:
                self._skip -= 1

        def handle_data(self, d):  # noqa: ANN001
            if not self._skip and d.strip():
                self.parts.append(d.strip())

    t = _T()
    t.feed(markup)
    return "\n".join(t.parts)



class OcrUnavailable(GuardRejection):
    """A scan needs OCR but no OCR server is configured — fail closed."""

    def __init__(self) -> None:
        super().__init__(
            503,
            "document appears scanned and the OCR service is not configured",
            "スキャン文書のようですが、OCR サービスが構成されていません",
        )


def find_phrase_boxes(regions: list[LayoutRegion], phrase: str) -> list[list[float]]:
    """Phrase → canonical bbox(es) over parsed regions — the §6.1 TRUST
    primitive at region granularity.

    NOTE: LiteParse's own ``search_items()`` is unusable through the 2.0.7
    Python binding (the native fn rejects the wrapper's TextItem dataclass —
    upstream bug, verified). Single-region containment first; then a merge
    over consecutive same-page regions for phrases spanning items.
    """
    phrase = phrase.strip()
    if not phrase:
        return []
    hits = [r.bbox for r in regions if r.bbox and phrase in (r.content or "")]
    if hits:
        return hits
    # adjacent-merge: phrase spans consecutive regions on one page
    out: list[list[float]] = []
    for i in range(len(regions)):
        texts: list[str] = []
        boxes: list[list[float]] = []
        for j in range(i, min(i + 8, len(regions))):
            r = regions[j]
            if r.page_number != regions[i].page_number or not r.bbox:
                break
            texts.append(r.content or "")
            boxes.append(r.bbox)
            if phrase in "".join(texts):
                # tightest window only: the FIRST region must be load-bearing
                # (otherwise a later start index finds the same match tighter)
                if phrase not in "".join(texts[1:]):
                    out.append(
                        [
                            min(b[0] for b in boxes),
                            min(b[1] for b in boxes),
                            max(b[2] for b in boxes),
                            max(b[3] for b in boxes),
                        ]
                    )
                break
    return out


def _safe_suffix(filename: str) -> str:
    """Extension only — the filename itself NEVER touches the filesystem
    (traversal guard); LiteParse routes conversion by extension."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return f".{ext}" if _SAFE_EXT.fullmatch(ext) else ".bin"


OCR_LANGUAGE = (os.environ.get("SHINRAI_OCR_LANGUAGE") or "ja").strip() or "ja"


class LiteParseTextParser:
    """Implements interfaces.TextParser via LiteParse 2.0.7."""

    def __init__(
        self,
        ocr_server_url: str | None = None,
        *,
        dpi: float = DEFAULT_DPI,
        max_pages: int = MAX_PAGES,
        ocr: bool = True,
    ) -> None:
        # ocr=False: no OCR at all, whatever SHINRAI_OCR_URL says (None alone falls back to the env).
        self.ocr_server_url = (ocr_server_url or os.environ.get("SHINRAI_OCR_URL") or None) if ocr else None
        self.dpi = dpi
        self.max_pages = max_pages

    def _engine(self, dpi: float | None = None) -> LiteParse:
        render_dpi = dpi if dpi is not None else self.dpi
        kwargs: dict = {
            "quiet": True,
            "max_pages": self.max_pages,
            "dpi": render_dpi,
            # furigana/ruby drops cleanly (B6) — re-evaluated at the WS eval
            "preserve_very_small_text": False,
        }
        if self.ocr_server_url:
            kwargs["ocr_enabled"] = True
            kwargs["ocr_server_url"] = self.ocr_server_url
            # "ja" keeps a JA-only OCR server working unchanged. Set
            # SHINRAI_OCR_LANGUAGE=auto against a server that also has the
            # Latin model: PaddleOCR-japan transliterates Latin text into
            # kana lookalikes ("macro avg" -> "MaCrO コVB"), so a non-JA page
            # must be re-read by the en engine (ocr-server picks per page).
            kwargs["ocr_language"] = OCR_LANGUAGE
        else:
            # A11: never let the bundled-Tesseract path engage
            kwargs["ocr_enabled"] = False
        return LiteParse(**kwargs)


    def _parse_image_via_ocr(self, data: bytes) -> ParsedDocument:
        """Standalone image → one-page PDF via pypdfium2 (1px = 1pt) → the
        NORMAL PDF lane (density gate → LiteParse's own OCR client). No
        ImageMagick/ghostscript detour, no network code in this tree, and
        OCR bboxes come back in the image's own pixel space."""
        if not self.ocr_server_url:
            if _TESSERACT_FALLBACK:
                return self._parse_image_via_tesseract(data)
            raise OcrUnavailable()
        import io as _io

        import pypdfium2 as pdfium
        import PIL.Image

        try:
            pil = PIL.Image.open(_io.BytesIO(data))
            pil.load()
        except Exception as exc:  # noqa: BLE001
            raise GuardRejection(422, "unreadable image", "画像を読み込めません") from exc
        # A TIFF's frames are PAGES — a fax is one file of several — so each becomes a page. A GIF's or WebP's
        # frames are animation: only the first is the picture.
        n_frames = int(getattr(pil, "n_frames", 1) or 1) if (pil.format or "").upper() == "TIFF" else 1
        check_page_count(n_frames)
        frames = []
        for i in range(n_frames):
            pil.seek(i)
            check_pixel_budget(pil.width, pil.height, 72.0)
            frames.append(pil.convert("RGB"))

        pdf = pdfium.PdfDocument.new()
        try:
            for frame in frames:
                img = pdfium.PdfImage.new(pdf)
                img.set_bitmap(pdfium.PdfBitmap.from_pil(frame))
                img.set_matrix(pdfium.PdfMatrix().scale(frame.width, frame.height))
                page = pdf.new_page(frame.width, frame.height)
                page.insert_obj(img)
                page.gen_content()
            buf = _io.BytesIO()
            pdf.save(buf)
        finally:
            pdf.close()
        # The wrapped page is 1pt = 1px, so rendering at 72 dpi IS the image's
        # native resolution. Re-rasterizing at self.dpi (300, the born-digital
        # recall fix) upsamples an already-raster source ×(dpi/72)² — zero new
        # information, and it blew every image > ~2.9MP past the pixel budget
        # (413 on ordinary smartphone/scan photos — found by the NDL eval).
        parsed = self._native_image_parser().parse(buf.getvalue(), "wrapped-image.pdf")
        parsed.parser_meta["image_px"] = [frames[0].width, frames[0].height]
        parsed.parser_meta["image_frames"] = len(frames)
        return parsed

    def _parse_image_via_tesseract(self, data: bytes) -> ParsedDocument:
        """Opt-in local image OCR fallback for development / appliance recovery.

        The default production path still requires the on-prem OCR server. This
        fallback only runs when SHINRAI_TESSERACT_FALLBACK=1 and a local binary
        already exists, so it never downloads traineddata or silently changes the
        client deployment contract.
        """
        exe = shutil.which("tesseract")
        if not exe:
            raise OcrUnavailable()

        import io as _io

        import PIL.Image

        try:
            pil = PIL.Image.open(_io.BytesIO(data))
            pil.load()
        except Exception as exc:  # noqa: BLE001
            raise GuardRejection(422, "unreadable image", "画像を読み込めません") from exc
        check_pixel_budget(pil.width, pil.height, 72.0)

        with tempfile.TemporaryDirectory(prefix="shinrai-tess-") as td:
            img_path = Path(td) / "image.png"
            pil.convert("RGB").save(img_path)
            proc = subprocess.run(
                [exe, str(img_path), "stdout", "-l", _TESSERACT_LANG, "--psm", "6"],
                check=False,
                capture_output=True,
                text=True,
                timeout=_TESSERACT_TIMEOUT_S,
            )
        if proc.returncode != 0:
            raise OcrUnavailable()

        text = scrub_nul(proc.stdout or "").strip()
        return ParsedDocument(
            text=text,
            segments=[TextSegment("page", 0, 0, len(text))],
            source_kind="image_ocr",
            page_count=1,
            ocr_used=True,
            parser_meta={
                "ocr_engine": "tesseract",
                "ocr_lang": _TESSERACT_LANG,
                "image_px": [pil.width, pil.height],
            },
        )

    def _parse_pdf_via_tesseract(self, data: bytes) -> ParsedDocument:
        """Opt-in local OCR fallback for scanned PDFs.

        This is deliberately behind SHINRAI_TESSERACT_FALLBACK=1. Production
        appliances should use the on-prem OCR server, but local evals and
        recovery runs can still exercise the Factory PDF path without cloud
        OCR or PyMuPDF.
        """
        exe = shutil.which("tesseract")
        if not exe:
            raise OcrUnavailable()

        try:
            doc = pdfium.PdfDocument(data)
        except Exception as exc:  # noqa: BLE001
            raise GuardRejection(422, "unreadable PDF", "PDF を読み込めません") from exc

        parts: list[str] = []
        segments: list[TextSegment] = []
        pos = 0
        page_count = 0
        render_dpi = self._guard_pdf_pixels(data)
        try:
            page_count = len(doc)
            check_page_count(page_count)
            with tempfile.TemporaryDirectory(prefix="shinrai-tess-pdf-") as td:
                td_path = Path(td)
                for i in range(page_count):
                    page = doc[i]
                    w_pt, h_pt = page.get_size()
                    check_pixel_budget(w_pt, h_pt, render_dpi)
                    bitmap = page.render(scale=render_dpi / 72.0)
                    image = bitmap.to_pil().convert("RGB")
                    img_path = td_path / f"page-{i + 1}.png"
                    image.save(img_path)
                    proc = subprocess.run(
                        [exe, str(img_path), "stdout", "-l", _TESSERACT_LANG, "--psm", "6"],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=_TESSERACT_TIMEOUT_S,
                    )
                    if proc.returncode != 0:
                        raise OcrUnavailable()
                    page_text = scrub_nul(proc.stdout or "").strip()
                    if i > 0:
                        pos += len(PAGE_JOIN)
                    segments.append(
                        TextSegment(
                            kind="page",
                            index=i,
                            char_start=pos,
                            char_end=pos + len(page_text),
                        )
                    )
                    parts.append(page_text)
                    pos += len(page_text)
        finally:
            doc.close()

        return ParsedDocument(
            text=PAGE_JOIN.join(parts),
            segments=segments,
            source_kind="pdf_ocr",
            page_count=page_count,
            ocr_used=True,
            parser_meta={
                "ocr_engine": "tesseract",
                "ocr_lang": _TESSERACT_LANG,
                "dpi": render_dpi,
            },
        )

    def _parse_without_ocr(self, data: bytes, filename: str) -> ParsedDocument:
        """The OCR server could not be reached — a fact about the service, not the document. Read what the file
        holds without it: a page with a text layer is read from that layer; a file without one (a scan, an image)
        cannot be read until OCR is back, which is a 503 the caller retries, never a verdict on the file."""
        offline = LiteParseTextParser(dpi=self.dpi, max_pages=self.max_pages, ocr=False)
        try:
            doc = offline.parse(data, filename)
        except OcrUnavailable as exc:
            raise GuardRejection(
                503,
                "document appears scanned and the OCR service is unreachable; try again later",
                "スキャン文書のようですが、OCR サービスに接続できません。しばらくしてから再試行してください",
            ) from exc
        doc.parser_meta["ocr_unavailable"] = True
        return doc

    def _native_image_parser(self) -> "LiteParseTextParser":
        """Sibling parser that rasterizes wrapped images at native (72 dpi on
        a 1pt=1px page) resolution; identity when already at 72."""
        if self.dpi == 72.0:
            return self
        return LiteParseTextParser(self.ocr_server_url, dpi=72.0, max_pages=self.max_pages)

    # ── TextParser ───────────────────────────────────────────────────────────
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext in _TEXT_EXTENSIONS:
            return self._parse_plain_text(data)
        if ext in _IMAGE_EXTENSIONS:
            # standalone images go STRAIGHT to the on-prem OCR server —
            # LiteParse's image lane detours via ImageMagick→PDF, which the
            # IM security policy (correctly, no ghostscript) blocks.
            return self._parse_image_via_ocr(data)

        if ext == "pptx":
            try:
                return self._parse_pptx(data, filename)
            except Exception as exc:  # noqa: BLE001
                # dep missing or parse error — fall back to LiteParse (LO funnel)
                # so we never 500 on a supported format.
                try:
                    import logging
                    logging.getLogger("shinrai-ingest").warning("pptx direct extraction failed for %s, falling back: %s", filename, exc)
                except Exception:
                    pass

        # THE pixel-budget guard, now on the LIVE path (was dead in
        # screenshot_pages only): LiteParse rasterizes low-density/scanned PDF
        # pages at self.dpi to OCR them — a huge-MediaBox PDF is a memory bomb
        # that the file-size cap cannot see. Reject oversized pages BEFORE the
        # native render. (Non-PDF inputs are bounded by the upload + page caps.)
        render_dpi = self.dpi
        if ext == "pdf" or (not ext and data[:5] == b"%PDF-"):
            render_dpi = self._guard_pdf_pixels(data)

        try:
            with tempfile.TemporaryDirectory(prefix="shinrai-ingest-") as td:
                path = Path(td) / f"upload{_safe_suffix(filename)}"
                path.write_bytes(data)
                result = self._engine(render_dpi).parse(path)
        except Exception as exc:  # noqa: BLE001
            if self.ocr_server_url and _ocr_unreachable(exc):
                return self._parse_without_ocr(data, filename)
            if "ocr failed" in str(exc).lower():
                # the OCR hop refused/failed the page (e.g. its transport cap)
                # — an input-shaped failure, never a 500 traceback
                raise GuardRejection(
                    422,
                    "OCR could not process this document's pages",
                    "この文書のページをOCR処理できませんでした",
                ) from exc
            if "unsupported file format" in str(exc).lower():
                # fail HONEST, never 500: decodable text gets the plaintext
                # lane (html additionally tag-stripped); binary gets a 415.
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    raise GuardRejection(
                        415,
                        f"unsupported file format: .{ext}",
                        f"未対応のファイル形式です: .{ext}",
                    ) from exc
                if ext in {"html", "htm"}:
                    text = _strip_html(text)
                return self._parse_plain_text(text.encode("utf-8"))
            raise

        check_page_count(len(result.pages))

        # build the combined text OURSELVES so page-segment offsets are exact
        parts: list[str] = []
        segments: list[TextSegment] = []
        regions: list[LayoutRegion] = []
        chars_per_page: list[int] = []
        pos = 0
        ocr_seen = False
        for i, page in enumerate(result.pages):
            page_text = scrub_nul(page.text or "")
            chars_per_page.append(len(page_text.strip()))
            if i > 0:
                pos += len(PAGE_JOIN)
            segments.append(
                TextSegment(kind="page", index=i, char_start=pos, char_end=pos + len(page_text))
            )
            parts.append(page_text)
            pos += len(page_text)

            for item in page.text_items:
                if item.confidence is not None and item.confidence < 1.0:
                    ocr_seen = True
                if len(regions) >= MAX_REGIONS:
                    continue
                try:
                    bbox = coords.validate_bbox(
                        [item.x, item.y, item.x + item.width, item.y + item.height]
                    )
                except ValueError:
                    continue  # fail-soft: a degenerate box never kills ingest
                regions.append(
                    LayoutRegion(
                        region_index=len(regions),
                        element_type="text",
                        page_number=i + 1,
                        bbox=bbox,
                        content=scrub_nul(item.text or ""),
                    )
                )

        text = PAGE_JOIN.join(parts)
        n_pages = max(len(result.pages), 1)
        avg_density = sum(chars_per_page) / n_pages
        if avg_density < SCAN_DENSITY_CHARS_PER_PAGE and not self.ocr_server_url:
            if _TESSERACT_FALLBACK and (ext == "pdf" or data[:5] == b"%PDF-"):
                return self._parse_pdf_via_tesseract(data)
            raise OcrUnavailable()

        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="ocr" if ocr_seen else "born_digital",
            page_count=len(result.pages),
            ocr_used=ocr_seen,
            layout_regions=regions,
            parser_meta={
                "chars_per_page": chars_per_page,
                "density_analytics_threshold": DENSITY_ANALYTICS_THRESHOLD,
                "low_density_pages": [
                    i + 1 for i, c in enumerate(chars_per_page) if c < DENSITY_ANALYTICS_THRESHOLD
                ],
                "dpi": render_dpi,
            },
        )

    def _guard_pdf_pixels(self, data: bytes) -> float:
        """Return the highest safe render DPI for this PDF.

        300 DPI remains the default for normal Japanese scans, but factory CAD
        packets can have very large MediaBoxes. If the page is safe at a lower
        DPI, downshift instead of rejecting; if even 72 DPI exceeds the budget,
        fail closed before rasterization.
        """
        effective_dpi = self.dpi
        try:
            doc = pdfium.PdfDocument(data)
        except Exception:
            return effective_dpi
        try:
            check_page_count(len(doc))
            for i in range(len(doc)):
                w, h = doc[i].get_size()
                try:
                    check_pixel_budget(w, h, self.dpi)
                    continue
                except GuardRejection as exc:
                    if exc.status_code != 413:
                        raise
                check_pixel_budget(w, h, 72.0)
                safe_dpi = math.floor(math.sqrt(PIXEL_BUDGET_PER_PAGE / (w * h)) * 72.0)
                effective_dpi = min(effective_dpi, max(72.0, float(safe_dpi)))
            return effective_dpi
        finally:
            doc.close()

    def _parse_plain_text(self, data: bytes) -> ParsedDocument:
        text = scrub_nul(data.decode("utf-8", errors="replace")).strip()
        return ParsedDocument(
            text=text,
            segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
            source_kind="text",
            page_count=None,
        )

    def _parse_pptx(self, data: bytes, filename: str) -> ParsedDocument:
        """Direct extraction for .pptx using python-pptx.

        Walks all slides and shapes (text frames + tables) to collect full
        readable content per slide. This bypasses LO→PDF conversion quality
        issues and the OCR decode path that was causing partial results and
        occasional decode errors for Japanese decks.
        """
        import io as _io

        from pptx import Presentation

        prs = Presentation(_io.BytesIO(data))
        parts: list[str] = []
        segments: list[TextSegment] = []
        regions: list[LayoutRegion] = []
        pos = 0
        for si, slide in enumerate(prs.slides):
            slide_texts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        t = (para.text or "").strip()
                        if t:
                            slide_texts.append(t)
                if shape.has_table:
                    for row in shape.table.rows:
                        cells = [(c.text or "").strip() for c in row.cells]
                        if any(cells):
                            slide_texts.append(" | ".join(cells))
            page_text = scrub_nul("\n".join(slide_texts))
            if si > 0:
                pos += len(PAGE_JOIN)
            segments.append(
                TextSegment(kind="page", index=si, char_start=pos, char_end=pos + len(page_text))
            )
            parts.append(page_text)
            pos += len(page_text)

            if page_text.strip() and len(regions) < MAX_REGIONS:
                # Placeholder bbox (slide normalized); page+content match still
                # works for citations. Real per-shape bboxes would require a
                # render pass.
                regions.append(
                    LayoutRegion(
                        region_index=len(regions),
                        element_type="text",
                        page_number=si + 1,
                        bbox=[0, 0, 1000, 1000],
                        content=page_text[:300],
                    )
                )

        text = PAGE_JOIN.join(parts)
        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="office",
            page_count=len(prs.slides),
            ocr_used=False,
            layout_regions=regions,
            parser_meta={"slides": len(prs.slides)},
        )

    # ── screenshots (pixel-guarded) ──────────────────────────────────────────
    def screenshot_pages(
        self, data: bytes, filename: str, page_numbers: list[int] | None = None
    ) -> list[dict]:
        """Per-page PNG via LiteParse, behind the pixel budget. Plain-text
        formats are refused cleanly (they have no pages)."""
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext in _TEXT_EXTENSIONS:
            raise GuardRejection(
                415,
                "plain-text formats have no pages to screenshot",
                "テキスト形式にはスクリーンショット対象のページがありません",
            )
        with tempfile.TemporaryDirectory(prefix="shinrai-ingest-") as td:
            path = Path(td) / f"upload{_safe_suffix(filename)}"
            path.write_bytes(data)
            parsed = self._engine().parse(path)
            check_page_count(len(parsed.pages))
            for page in parsed.pages:
                check_pixel_budget(page.width, page.height, self.dpi)
            shots = self._engine().screenshot(path, page_numbers=page_numbers)
        return [
            {
                "page_num": s.page_num,
                "width": s.width,
                "height": s.height,
                "image_bytes": s.image_bytes,
            }
            for s in shots
        ]
