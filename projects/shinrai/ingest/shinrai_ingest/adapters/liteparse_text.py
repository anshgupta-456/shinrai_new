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

import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import math
from pathlib import Path

from liteparse import LiteParse

from shinrai_ingest import coords
from shinrai_ingest.adapters import image_text
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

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


def _env_positive_int(name: str, fallback: int) -> int:
    try:
        value = int(os.environ.get(name) or fallback)
    except ValueError:
        return fallback
    return value if value > 0 else fallback


# How many pages LiteParse sends to the OCR server at once. The library's own default is "CPU cores - 1" (15 here); the OCR
# server reads one page per engine at a time, so a flood only makes most of the requests time out — and LiteParse then drops
# those pages WITHOUT an error. Measured 2026-10-11 on a 25-page brochure: at the default, pages 11, 12 and 15 (chart images
# holding the batch statistics) came back as a title; at 1 or 2 workers every page was read. A page needs ~10 s on the GPU box,
# so the extra workers buy nothing but timeouts.
OCR_WORKERS = _env_positive_int("SHINRAI_INGEST_OCR_WORKERS", 2)
# A page still almost empty after the pass is read again on its own. The cap and the wall-clock budget keep a slow OCR server
# (the CPU fallback takes minutes a page) from turning one upload into an hour; 0 pages switches the rescue off.
OCR_RESCUE_MAX_PAGES = int(os.environ.get("SHINRAI_INGEST_OCR_RESCUE_PAGES", "12") or 0)
OCR_RESCUE_BUDGET_S = float(os.environ.get("SHINRAI_INGEST_OCR_RESCUE_BUDGET_S", "240") or 0)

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


# Looking for pictures is a pass over every page's objects: bounded, so a very long PDF does not pay for it page by page.
_IMAGE_SCAN_MAX_PAGES = 400


def _pdf_image_pages(data: bytes) -> list[int]:
    """1-based pages of a PDF that carry at least one image (a chart, a photo, a scan). Fail-soft: [] when it cannot tell.

    Part of the quality card's notion of an UNREAD page: a picture page with almost no text that OCR never read
    (shinrai_ingest/quality.py). Only the PDF itself knows which pages hold a picture.
    """
    try:
        doc = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001
        return []
    pages: list[int] = []
    try:
        for i in range(min(len(doc), _IMAGE_SCAN_MAX_PAGES)):
            page = doc[i]
            try:
                if any(True for _ in page.get_objects(filter=(pdfium_raw.FPDF_PAGEOBJ_IMAGE,))):
                    pages.append(i + 1)
            except Exception:  # noqa: BLE001
                continue
            finally:
                page.close()
    finally:
        doc.close()
    return pages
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
            kwargs["num_workers"] = OCR_WORKERS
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

        # A page the pass left almost empty although OCR is on was most likely DROPPED (a timed-out request is not an
        # error to the library): read those pages again, one at a time.
        rescued: dict[int, object] = {}
        is_pdf = ext == "pdf" or (not ext and data[:5] == b"%PDF-")
        if is_pdf:
            rescued = self._rescue_sparse_pages(data, result, render_dpi)

        # LiteParse OCRs a page only when its own text is sparse, so the text PRINTED IN A PICTURE on an ordinary page (a
        # certificate, a poster, a banner, a logo) was never read. Read each picture on its own.
        image_reads: dict[int, list] = {}
        image_report = image_text.PassReport()
        if is_pdf and self.ocr_server_url:
            image_reads, image_report = self._read_embedded_images(data, result, rescued)

        # build the combined text OURSELVES so page-segment offsets are exact
        parts: list[str] = []
        segments: list[TextSegment] = []
        regions: list[LayoutRegion] = []
        chars_per_page: list[int] = []
        pos = 0
        ocr_seen = False
        ocr_pages: list[int] = []
        # Mean OCR item confidence per page, None where OCR read nothing: the quality card's only evidence that a reading
        # (handwriting, a poor scan) should not be relied on. Measured: printed pages 0.96–0.97, handwriting 0.76–0.81.
        ocr_page_confidence: list[float | None] = []
        ocr_page_items: list[int] = []  # how many items each of those means rests on
        image_text_pages: list[int] = []
        image_pages = _pdf_image_pages(data) if is_pdf else []
        for i, page in enumerate(result.pages):
            page = rescued.get(i, page)
            scores = [float(it.confidence) for it in (page.text_items or []) if it.confidence is not None and it.confidence < 1.0]
            ocr_page_confidence.append(round(sum(scores) / len(scores), 3) if scores else None)
            ocr_page_items.append(len(scores))
            if scores:
                ocr_pages.append(i + 1)
            page_text = scrub_nul(page.text or "")
            image_items: list = []
            if i in image_reads:
                image_block, image_items = image_text.page_block(image_reads[i], page_text)
                if image_block:
                    page_text = f"{page_text}\n\n{image_block}" if page_text.strip() else image_block
                    ocr_seen = True
                    image_text_pages.append(i + 1)
                    if (i + 1) not in ocr_pages:
                        ocr_pages.append(i + 1)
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
            # Text read off a picture: its box is in PAGE points, so a citation highlights the picture's own rectangle.
            for item in image_items:
                if len(regions) >= MAX_REGIONS:
                    break
                try:
                    bbox = coords.validate_bbox(list(item.bbox))
                except ValueError:
                    continue
                regions.append(
                    LayoutRegion(
                        region_index=len(regions),
                        element_type="text",
                        page_number=i + 1,
                        bbox=bbox,
                        content=item.text,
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
                "rescued_pages": [i + 1 for i in sorted(rescued)],
                # The two facts the quality card needs to tell an UNREAD page from a short one (quality.py).
                "image_pages": image_pages,
                "ocr_pages": ocr_pages,
                **({"ocr_page_confidence": ocr_page_confidence, "ocr_page_items": ocr_page_items} if ocr_pages else {}),
                # What the picture pass did (shinrai_ingest/adapters/image_text.py).
                "image_text_pages": image_text_pages,
                "images_found": image_report.found,
                "images_read": image_report.read,
                "image_ocr_truncated": image_report.truncated,
                # The OCR server went away mid-pass: the pictures after that were never read — read the document again later.
                **({"ocr_unavailable": True} if image_report.unreachable else {}),
            },
        )

    def _read_embedded_images(self, data: bytes, result, rescued: dict[int, object]):
        """Read the pictures of a PDF that the page-level OCR did not → ({page index: [ImageRead]}, report)."""
        pages = [rescued.get(i, page) for i, page in enumerate(result.pages)]
        native_chars = [len(scrub_nul(p.text or "").strip()) for p in pages]
        images = image_text.list_page_images(data, native_chars)
        report = image_text.PassReport(found=len(images))
        if not images or image_text.IMAGE_OCR_MAX_IMAGES <= 0:
            return {}, report

        def already_read(image) -> bool:  # noqa: ANN001
            """The page's own OCR read this picture: enough of its items sit inside the picture's box."""
            x0, y0, x1, y1 = image.bbox
            inside = 0
            for it in pages[image.page].text_items or []:
                if it.confidence is None or it.confidence >= 1.0:
                    continue
                cx, cy = it.x + it.width / 2, it.y + it.height / 2
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    inside += 1
            return inside >= image_text.ALREADY_READ_ITEMS

        engines: dict[float, object] = {}

        def engine_for(dpi: float):
            if dpi not in engines:
                engines[dpi] = self._engine(dpi)
            return engines[dpi]

        try:
            doc = pdfium.PdfDocument(data)
        except Exception:  # noqa: BLE001
            return {}, report
        try:
            reads, report = image_text.read_images(
                images, doc, engine_for, already_read=already_read, is_unreachable=_ocr_unreachable
            )
        finally:
            doc.close()
        by_page: dict[int, list] = {}
        for read in reads:
            by_page.setdefault(read.image.page, []).append(read)
        return by_page, report

    def _rescue_sparse_pages(self, data: bytes, result, render_dpi: float) -> dict[int, object]:
        """Pages of `result` that are almost empty, with no OCR reading, read again on their own → {index: page}.

        Bounded (OCR_RESCUE_MAX_PAGES pages, OCR_RESCUE_BUDGET_S seconds) and fail-soft: a page that cannot be read again
        keeps what the first pass gave it, and an OCR server that stops answering ends the rescue — it is not asked again for
        every remaining page. A page only replaces the first reading if it carries more text.
        """
        if not self.ocr_server_url or OCR_RESCUE_MAX_PAGES <= 0:
            return {}

        def _has_ocr(page) -> bool:  # noqa: ANN001
            return any(it.confidence is not None and it.confidence < 1.0 for it in (page.text_items or []))

        candidates = [
            i
            for i, page in enumerate(result.pages)
            if len(scrub_nul(page.text or "").strip()) < DENSITY_ANALYTICS_THRESHOLD and not _has_ocr(page)
        ][:OCR_RESCUE_MAX_PAGES]
        if not candidates:
            return {}

        rescued: dict[int, object] = {}
        deadline = time.monotonic() + OCR_RESCUE_BUDGET_S
        try:
            source = pdfium.PdfDocument(data)
        except Exception:  # noqa: BLE001
            return {}
        try:
            engine = self._engine(render_dpi)
            for i in candidates:
                if time.monotonic() >= deadline:
                    break
                try:
                    one = pdfium.PdfDocument.new()
                    try:
                        one.import_pages(source, [i])
                        buf = io.BytesIO()
                        one.save(buf)
                    finally:
                        one.close()
                    with tempfile.TemporaryDirectory(prefix="shinrai-rescue-") as td:
                        path = Path(td) / "page.pdf"
                        path.write_bytes(buf.getvalue())
                        again = engine.parse(path)
                except Exception as exc:  # noqa: BLE001
                    if _ocr_unreachable(exc):
                        break  # the server is gone: say so once, do not ask for every page
                    continue
                if not again.pages:
                    continue
                better = again.pages[0]
                if len(scrub_nul(better.text or "").strip()) > len(scrub_nul(result.pages[i].text or "").strip()):
                    rescued[i] = better
        finally:
            source.close()
        return rescued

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

    def new_image_reader(self):
        """A reader for the pictures inside ONE Word / Excel / PowerPoint file (adapters/image_text.OfficeImageReader).

        Created per document: its image and time budgets are per document. None when there is no OCR server or the picture
        pass is switched off — the caller then reads no pictures and nothing else changes.
        """
        if not self.ocr_server_url or image_text.IMAGE_OCR_MAX_IMAGES <= 0:
            return None
        engines: dict[float, object] = {}

        def engine_for(dpi: float):
            if dpi not in engines:
                engines[dpi] = self._engine(dpi)
            return engines[dpi]

        return image_text.OfficeImageReader(engine_for, _ocr_unreachable)

    def _parse_pptx(self, data: bytes, filename: str) -> ParsedDocument:
        """Direct extraction for .pptx (parsers/pptx.py): text, groups, tables, charts, SmartArt, pictures, speaker notes.

        Bypasses LO→PDF conversion quality issues and the OCR decode path that was causing partial results and occasional
        decode errors for Japanese decks.
        """
        from shinrai_ingest.parsers.pptx import PptxParser

        return PptxParser(image_reader_factory=self.new_image_reader).parse(data, filename)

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
