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

import difflib
import io
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import time
import math
from pathlib import Path

from liteparse import LiteParse

from shinrai_ingest import coords
from shinrai_ingest.text_decode import decode_html, decode_text
from shinrai_ingest.text_hygiene import (
    capital_words,
    collapse_overprint,
    fix_capital_il,
    fix_missing_spaces,
    is_logo_noise,
    lost_items,
    page_is_overprinted,
    remove_snippets,
    repair_spaced_tokens,
    strip_icon_glyphs,
)
from shinrai_ingest.adapters import image_text
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from shinrai_ingest.guards import (
    GuardRejection,
    MAX_IMAGE_TOTAL_PIXELS,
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
# Native text lines put back per page when the OCR merge dropped them (0 = off), and the shortest line worth checking.
NATIVE_RESTORE_MAX_LINES = 40
NATIVE_RESTORE_MIN_CHARS = 6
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
# DEFAULT 1 since the OCR server became several processes behind a balancer (ocr-server/balancer.py, 3 on the model box): the pages in
# flight across ALL documents should not exceed the OCR processes, or the surplus waits in a queue and LiteParse gives up on it
# ("error sending request" -> the page is lost). MEASURED 2026-10-18, RL notes + TPC brochure + YEIDA brochure (80 pages) read at once:
# 2 workers each -> 929 s, 33 of 45 pages of two files failed first pass, the TPC brochure lost 30 chunks and its chart pages;
# 1 worker each -> 423 s, no failed page, every file whole. One document alone then reads on one process; raise this only when
# documents arrive one at a time (workers x documents in flight <= OCR processes).
OCR_WORKERS = _env_positive_int("SHINRAI_INGEST_OCR_WORKERS", 1)
# A page still almost empty after the pass is read again on its own. The cap and the wall-clock budget keep a slow OCR server
# (the CPU fallback takes minutes a page) from turning one upload into an hour; 0 pages switches the rescue off.
OCR_RESCUE_MAX_PAGES = int(os.environ.get("SHINRAI_INGEST_OCR_RESCUE_PAGES", "12") or 0)
OCR_RESCUE_BUDGET_S = float(os.environ.get("SHINRAI_INGEST_OCR_RESCUE_BUDGET_S", "240") or 0)
# A LONG PDF whose own text layer covers nearly every page is read WITHOUT page OCR. Measured 2026-11-08 on a 1,373-page textbook:
# with OCR on, LiteParse spent ~2 s on every born-digital page (20 pages: 40 s and 9 OCR requests, none kept; OCR off: 0.2 s), so the
# book needed hours and Core's 20-minute budget cut all twelve attempts. Text in its pictures is still read by the picture pass and
# its nearly empty pages by the rescue (both bounded and both OCR). Short documents are read exactly as before.
TEXT_LAYER_MIN_PAGES = _env_positive_int("SHINRAI_INGEST_TEXT_LAYER_PAGES", 200)
TEXT_LAYER_PAGE_CHARS = 200
TEXT_LAYER_COVERAGE = 0.95


def text_layer_covers(native_pages: list[str]) -> bool:
    """True when a PDF is long and its own text layer holds a page's worth of text on nearly every page."""
    if len(native_pages) < TEXT_LAYER_MIN_PAGES:
        return False
    rich = sum(1 for text in native_pages if len((text or "").strip()) >= TEXT_LAYER_PAGE_CHARS)
    return rich >= TEXT_LAYER_COVERAGE * len(native_pages)

_TEXT_EXTENSIONS = frozenset(
    {"txt", "md", "json", "yaml", "yml", "xml", "log", "ini", "conf", "toml"}
)
_SAFE_EXT = re.compile(r"^[a-z0-9]{1,8}$")
_HTML_EXTENSIONS = frozenset({"html", "htm"})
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


_CONVERTERS = ("LibreOffice", "ImageMagick")


def _missing_converter(exc: BaseException) -> str | None:
    """The converter LiteParse says is not installed ("conversion error: LibreOffice is not installed. …"), else None.

    It must name one of the two converters LiteParse shells out to: "is not installed" alone also appears in unrelated
    errors (a font, a codec), and those are not a gap in the server."""
    text = str(exc)
    if "conversion error" not in text.lower() or "is not installed" not in text.lower():
        return None
    for tool in _CONVERTERS:
        if f"{tool} is not installed".lower() in text.lower():
            return tool
    return None


def _safe_suffix(filename: str) -> str:
    """Extension only — the filename itself NEVER touches the filesystem
    (traversal guard); LiteParse routes conversion by extension."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return f".{ext}" if _SAFE_EXT.fullmatch(ext) else ".bin"


OCR_LANGUAGE = (os.environ.get("SHINRAI_OCR_LANGUAGE") or "ja").strip() or "ja"


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())


def _squash_with_index(line: str) -> tuple[str, list[int]]:
    """`_squash(line)` plus, for every character of it, the index in `line` it came from."""
    chars: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(line):
        for c in _squash(ch):
            chars.append(c)
            where.append(i)
    return "".join(chars), where


def _page_size(doc: "pdfium.PdfDocument", i: int) -> tuple[float, float]:
    """Page i's size, the page closed again at once.

    A page left for the garbage collector can be finalized while doc.close() walks the document's set of open pages, and
    pypdfium2 then raises "Set changed size during iteration": the document fails at random. Closed here, it is not in
    that set any more when the document closes.
    """
    page = doc[i]
    try:
        return page.get_size()
    finally:
        page.close()


def _page_text(doc: "pdfium.PdfDocument", i: int) -> str:
    """Page i's own text, its text page and page closed again at once (see _page_size)."""
    page = doc[i]
    try:
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range() or ""
        finally:
            textpage.close()
    finally:
        page.close()


def _pdf_native_page_texts(data: bytes) -> list[str]:
    """The PDF's own text, page by page, as pdfium reads it (whole lines, whatever the page rotation). [] if it cannot be opened."""
    try:
        doc = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001
        return []
    try:
        return [_page_text(doc, i) for i in range(len(doc))]
    except Exception:  # noqa: BLE001
        return []
    finally:
        doc.close()


def defragment_page(page_text: str, native_text: str) -> str:
    """The layout read of a page that came back in tiny pieces → the PDF's own whole lines, when both hold the same letters."""
    page_lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    native_lines = [ln.strip() for ln in native_text.replace(chr(13), "").splitlines() if ln.strip()]
    if len(page_lines) < 4 or not native_lines:
        return page_text
    a, b = _squash(page_text), _squash(native_text)
    if not b or abs(len(a) - len(b)) > 0.03 * max(len(a), len(b)) or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.97:
        return page_text
    mean = lambda ls: sum(len(x) for x in ls) / len(ls)  # noqa: E731
    if mean(page_lines) > 0.4 * mean(native_lines):
        return page_text
    return chr(10).join(native_lines)


# The longest native line worth repairing a fragment of; the split search below is quadratic in it.
_REPAIR_MAX_KEY = 160


def _repair_line(line: str, native: str) -> tuple[str, int] | None:
    """`line` with the part of it that is a cut-short copy of `native` replaced by `native` → (new line, letters matched), else None.

    The merge cut the middle out ("Our Website:        .du.ac.in/      22" for "Our Website: https://tnpfot.du.ac.in/"): the native text
    is START + missing middle + END of what the line holds, and the rest of the line ("22", the page number) is someone else's. Both
    START and END must be present and together cover at least half of the native line, so a loose resemblance is never repaired."""
    want = _squash(native)
    if not 6 <= len(want) <= _REPAIR_MAX_KEY:
        return None
    key, where = _squash_with_index(line)
    if len(key) < 6 or len(key) >= len(want) + 40:
        return None
    best: tuple[int, int, int] | None = None  # (letters matched, start in key, end in key)
    for cut in range(1, len(want) - 1):
        head = want[:cut]
        for tail_at in range(cut + 1, len(want)):
            joined = head + want[tail_at:]
            if len(joined) * 2 < len(want) or len(joined) < 6:
                continue
            pos = key.find(joined)
            if pos < 0 or (best is not None and len(joined) <= best[0]):
                continue
            best = (len(joined), pos, pos + len(joined))
    if best is None:
        return None
    n, a, b = best
    first, last = where[a], where[b - 1] + 1
    # The letters matched, but the fragment's own trailing punctuation ("/" after ".du.ac.in") sits just past the span: the native text
    # already ends with it, so it is consumed too (else the splice reads "…du.ac.in//").
    tail = re.search(r"[^\w\s]+$", native)
    if tail and line.startswith(tail.group(0), last):
        last += len(tail.group(0))
    return f"{line[:first]}{native}{line[last:]}", n


def place_restored_lines(page_text: str, restored: list[tuple[str, tuple[float, float, float, float]]]) -> tuple[str, list[str]]:
    """Put native text lines the OCR merge dropped back into `page_text` -> (new page text, lines that found no home).

    A line the merge cut short is REPAIRED where it stands (`_repair_line`), so a link stays among the contact details it belongs to.
    Appended as its own paragraph, `Our Website: https://tnpfot.du.ac.in/` became an orphan 37-character chunk that retrieval never
    matched to "the website on the Contact Us page". Only a line with no fragment to repair is appended."""
    lines = page_text.split("\n")
    homeless: list[str] = []
    for text, _bbox in restored:
        best: tuple[int, int, str] | None = None
        for i, line in enumerate(lines):
            fixed = _repair_line(line, text)
            if fixed is not None and (best is None or fixed[1] > best[0]):
                best = (fixed[1], i, fixed[0])
        if best is None:
            homeless.append(text)
        else:
            lines[best[1]] = best[2]
    return "\n".join(lines), homeless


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

    def _engine(self, dpi: float | None = None, page_ocr: bool = True) -> LiteParse:
        """page_ocr=False: this read uses the PDF's own text only, even with an OCR server configured (text_layer_covers)."""
        render_dpi = dpi if dpi is not None else self.dpi
        kwargs: dict = {
            "quiet": True,
            "max_pages": self.max_pages,
            "dpi": render_dpi,
            # furigana/ruby drops cleanly (B6) — re-evaluated at the WS eval
            "preserve_very_small_text": False,
        }
        if self.ocr_server_url and page_ocr:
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
        # Every frame is held decoded until the PDF is built, so the frames TOGETHER need a ceiling, not only each one: a few-MB
        # TIFF can declare thousands of large, highly compressible frames and ask for hundreds of GB.
        total_px = 0
        for i in range(n_frames):
            pil.seek(i)
            check_pixel_budget(pil.width, pil.height, 72.0)
            total_px += pil.width * pil.height
            if total_px > MAX_IMAGE_TOTAL_PIXELS:
                raise GuardRejection(
                    413,
                    "image exceeds the total pixel budget across its frames",
                    "画像の全フレーム合計がピクセル上限を超えています",
                )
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
        if ext in _HTML_EXTENSIONS:
            # read in the charset the page declares (a Shift-JIS .html used to be refused with a 415), scripts and styles dropped
            return self._parse_plain_text(_strip_html(decode_html(data)).encode("utf-8"))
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
        is_pdf = ext == "pdf" or (not ext and data[:5] == b"%PDF-")
        if is_pdf:
            render_dpi = self._guard_pdf_pixels(data)
        native_pages = _pdf_native_page_texts(data) if is_pdf else []
        skip_page_ocr = bool(self.ocr_server_url) and text_layer_covers(native_pages)

        try:
            with tempfile.TemporaryDirectory(prefix="shinrai-ingest-") as td:
                path = Path(td) / f"upload{_safe_suffix(filename)}"
                path.write_bytes(data)
                engine = self._engine(render_dpi, page_ocr=False) if skip_page_ocr else self._engine(render_dpi)
                result = engine.parse(path)
        except Exception as exc:  # noqa: BLE001
            if self.ocr_server_url and _ocr_unreachable(exc):
                return self._parse_without_ocr(data, filename)
            missing = _missing_converter(exc)
            if missing:
                # The HOST lacks the converter this format needs (LibreOffice for legacy .doc/.ppt/.xls/.rtf/.odt) — nothing
                # is wrong with the file, and a retry cannot help. Say so, with the way out, instead of an opaque 500.
                raise GuardRejection(
                    415,
                    f"a .{ext} file needs {missing} to be read, and it is not installed on this server — "
                    "save the file as .docx / .pptx / .xlsx (or PDF) and upload it again",
                    f".{ext} ファイルの読み取りには {missing} が必要ですが、このサーバーにはインストールされていません。"
                    "ファイルを .docx / .pptx / .xlsx（または PDF）として保存し、もう一度アップロードしてください",
                ) from exc
            reason = str(exc).lower()
            if "password required" in reason or "incorrect password" in reason:
                raise GuardRejection(
                    422,
                    "this PDF is password-protected — remove the password (print it to a new PDF) and upload it again",
                    "このPDFはパスワードで保護されています。パスワードを解除（新しいPDFとして印刷保存）して、もう一度アップロードしてください",
                ) from exc
            if ext == "pdf" and ("invalid pdf" in reason or "pdf error" in reason):
                raise GuardRejection(
                    422,
                    "this PDF is damaged or empty and cannot be opened — export it again and upload it again",
                    "このPDFは破損しているか空のため開けません。もう一度書き出してアップロードしてください",
                ) from exc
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
        if is_pdf:
            rescued = self._rescue_sparse_pages(data, result, render_dpi)

        # LiteParse OCRs a page only when its own text is sparse, so the text PRINTED IN A PICTURE on an ordinary page (a
        # certificate, a poster, a banner, a logo) was never read. Read each picture on its own.
        image_reads: dict[int, list] = {}
        image_report = image_text.PassReport()
        # Without page OCR the main read IS the text layer: there is no merge that could have dropped a line of it.
        native_dropped = self._native_text_dropped(data, result, rescued, render_dpi) if is_pdf and not skip_page_ocr else {}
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
        logo_noise_dropped = 0
        lost_items_restored = 0
        image_pages = _pdf_image_pages(data) if is_pdf else []
        # What the document itself spells in capitals (text_hygiene.fix_capital_il corrects "IClCl" only against that evidence).
        caps_vocab = capital_words([scrub_nul(rescued.get(k, pg).text or "") for k, pg in enumerate(result.pages)]) if self.ocr_server_url else {}

        def tidy(text: str, i: int, ocr: bool) -> str:
            """Put back e-mail addresses / links / decimals the layout merge split (from the PDF's own text), and fix capital-I misreads in OCR text."""
            if i < len(native_pages) and native_pages[i]:
                text = repair_spaced_tokens(text, native_pages[i])
            return fix_missing_spaces(fix_capital_il(text, caps_vocab)) if ocr else text

        for i, page in enumerate(result.pages):
            page = rescued.get(i, page)
            scores = [float(it.confidence) for it in (page.text_items or []) if it.confidence is not None and it.confidence < 1.0]
            ocr_page_confidence.append(round(sum(scores) / len(scores), 3) if scores else None)
            ocr_page_items.append(len(scores))
            if scores:
                ocr_pages.append(i + 1)
            # Overprinted ("fake bold") glyphs come back as "PPllaacceemmeenntt": collapse them before offsets are computed.
            page_text = strip_icon_glyphs(collapse_overprint(scrub_nul(page.text or "")))
            if not scores and i < len(native_pages):
                page_text = defragment_page(page_text, native_pages[i])
            page_text = tidy(page_text, i, bool(scores))
            # A logo in the header read as short low-confidence "words" is not text: leave it out of the text and the regions.
            page_mean = sum(scores) / len(scores) if scores else None
            noise = [
                it
                for it in (page.text_items or [])
                if is_logo_noise(
                    scrub_nul(it.text or ""), it.confidence, float(getattr(it, "y", 0.0) or 0.0), float(getattr(page, "height", 0.0) or 0.0), page_mean
                )
            ]
            if noise:
                page_text = remove_snippets(page_text, [scrub_nul(it.text or "") for it in noise])
                logo_noise_dropped += len(noise)
            noise_ids = {id(it) for it in noise}
            if scores:
                # items the layout merge left out of the page text (chart tick labels) are added back, in reading order
                read_items = sorted(
                    (it for it in (page.text_items or []) if id(it) not in noise_ids and it.confidence is not None and it.confidence < 1.0),
                    key=lambda it: (round(float(getattr(it, "y", 0.0) or 0.0) / 8.0), float(getattr(it, "x", 0.0) or 0.0)),
                )
                lost = lost_items([tidy(scrub_nul(it.text or ""), i, True) for it in read_items], page_text)
                if lost:
                    page_text = f"{page_text}\n\n{' '.join(lost)}" if page_text.strip() else " ".join(lost)
                    lost_items_restored += len(lost)
            image_items: list = []
            if i in image_reads:
                image_block, image_items = image_text.page_block(image_reads[i], page_text)
                image_block = fix_missing_spaces(fix_capital_il(image_block, caps_vocab))
                if image_block:
                    page_text = f"{page_text}\n\n{image_block}" if page_text.strip() else image_block
                    ocr_seen = True
                    image_text_pages.append(i + 1)
                    if (i + 1) not in ocr_pages:
                        ocr_pages.append(i + 1)
            restored = native_dropped.get(i, [])
            if restored:
                page_text, homeless = place_restored_lines(page_text, restored)
                if homeless:
                    block = "\n".join(homeless)
                    page_text = f"{page_text}\n\n{block}" if page_text.strip() else block
            chars_per_page.append(len(page_text.strip()))
            if i > 0:
                pos += len(PAGE_JOIN)
            segments.append(
                TextSegment(kind="page", index=i, char_start=pos, char_end=pos + len(page_text))
            )
            parts.append(page_text)
            pos += len(page_text)

            for item in page.text_items:
                if id(item) in noise_ids:
                    continue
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
                        content=tidy(
                            strip_icon_glyphs(collapse_overprint(scrub_nul(item.text or ""))),
                            i,
                            item.confidence is not None and item.confidence < 1.0,
                        ),
                    )
                )
            # Native text put back after the OCR merge dropped it: its box is the text layer's own.
            for text, (x, y, w, h) in restored:
                if len(regions) >= MAX_REGIONS:
                    break
                try:
                    bbox = coords.validate_bbox([x, y, x + w, y + h])
                except ValueError:
                    continue
                regions.append(LayoutRegion(region_index=len(regions), element_type="text", page_number=i + 1, bbox=bbox, content=text))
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
                        content=fix_capital_il(item.text, caps_vocab),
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
                # A long born-digital PDF: the main read used its text layer only (text_layer_covers).
                **({"page_ocr": "skipped_text_layer"} if skip_page_ocr else {}),
                # The two facts the quality card needs to tell an UNREAD page from a short one (quality.py).
                "image_pages": image_pages,
                "ocr_pages": ocr_pages,
                **({"ocr_page_confidence": ocr_page_confidence, "ocr_page_items": ocr_page_items} if ocr_pages else {}),
                # What the picture pass did (shinrai_ingest/adapters/image_text.py).
                "image_text_pages": image_text_pages,
                "logo_noise_dropped": logo_noise_dropped,
                "lost_items_restored": lost_items_restored,
                "images_found": image_report.found,
                "images_read": image_report.read,
                "image_ocr_truncated": image_report.truncated,
                # The OCR server went away mid-pass: the pictures after that were never read — read the document again later.
                **({"ocr_unavailable": True} if image_report.unreachable else {}),
            },
        )

    def _native_text_dropped(self, data: bytes, result, rescued: dict[int, object], render_dpi: float) -> dict[int, list[tuple[str, tuple[float, float, float, float]]]]:
        """Native text lines the OCR merge dropped → {page index: [(text, (x, y, w, h))]}.

        With OCR on, LiteParse removes the native text it thinks OCR covered and OCR does not always return it: a page's only link
        (`https://tnpfot.du.ac.in/`) came back as `.du.ac.in/`. A native-only pass (no OCR: fast) says what the PDF's own text layer
        holds; a line of it whose letters are NOT in the merged page text is put back. Fail-soft: any error returns nothing, and a
        line that is already there (spacing aside) is never repeated.
        """
        if not self.ocr_server_url or NATIVE_RESTORE_MAX_LINES <= 0:
            return {}
        try:
            native = LiteParseTextParser(dpi=self.dpi, max_pages=self.max_pages, ocr=False)
            with tempfile.TemporaryDirectory(prefix="shinrai-native-") as td:
                path = Path(td) / "upload.pdf"
                path.write_bytes(data)
                again = native._engine(render_dpi).parse(path)
        except Exception:  # noqa: BLE001
            return {}
        if len(again.pages) != len(result.pages):
            return {}

        def squash(text: str) -> str:
            return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())

        out: dict[int, list[tuple[str, tuple[float, float, float, float]]]] = {}
        for i, page in enumerate(again.pages):
            merged = squash(scrub_nul(rescued.get(i, result.pages[i]).text or ""))
            lines = []
            # An overprinted page's text layer holds each line twice: clean AND doubled. Collapsing a doubled run alone cannot tell it is
            # overprinted (its digits stay), so it would not match the clean line and would be "restored" beside it: the page decides.
            over = page_is_overprinted([scrub_nul(it.text or "") for it in (page.text_items or [])])
            for it in sorted(page.text_items or [], key=lambda t: (round(t.y), t.x)):
                text = strip_icon_glyphs(collapse_overprint(scrub_nul(it.text or ""), over)).strip()
                key = squash(text)
                if len(key) < NATIVE_RESTORE_MIN_CHARS or key in merged:
                    continue
                lines.append((text, (float(it.x), float(it.y), float(it.width), float(it.height))))
                if len(lines) >= NATIVE_RESTORE_MAX_LINES:
                    break
            if lines:
                out[i] = lines
        return out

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
                w, h = _page_size(doc, i)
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
        text = scrub_nul(decode_text(data)).strip()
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
