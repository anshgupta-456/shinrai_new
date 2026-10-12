"""Text printed INSIDE the pictures of a PDF — a certificate, a poster, a banner, a logo, a chart — read on its own.

LiteParse OCRs a page only when the page's own text is sparse. Measured 2026-10-11 on a 25-page placement brochure: 0 OCR items
on pages with 1,000+ characters of text layer, and 7% of the words a reader can SEE never reached the index — a conference
certificate (paper id, title, authors), a summer-school poster (abstract, program, speakers, venue, dates), a hackathon banner,
a "Google Summer of Code" logo — all of it printed in pictures on pages that otherwise read fine.

So: find the pictures (the PDF knows where they are), crop each one at a higher resolution than the page was rendered at, read
the crop, keep what is reliably text and what the text layer does not already say, and hand it back with its box in PAGE
coordinates, so the citation that points at it highlights the right rectangle. A photograph yields low-confidence junk; the gate
below drops it. The pass is bounded (images, seconds) and fail-soft, and an OCR server that goes away ends it — the document is
then flagged so it is read again when OCR is back.

The crop is read by the SAME library and OCR server as everything else (a one-page PDF of the crop, 1 px = 1 pt at the crop
resolution, so the library's own render is 1:1); this module has no network code.
"""
from __future__ import annotations

import io
import math
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import PIL.Image
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from shinrai_ingest.guards import scrub_nul


def _nonneg_int(name: str, fallback: int) -> int:
    try:
        value = int(os.environ.get(name) or fallback)
    except ValueError:
        return fallback
    return value if value >= 0 else fallback


#: Pictures read per document (largest first). 0 switches the pass off.
IMAGE_OCR_MAX_IMAGES = _nonneg_int("SHINRAI_INGEST_IMAGE_OCR_MAX_IMAGES", 150)
#: Wall-clock seconds the pass may take. A picture takes 1 s (no text) to ~20 s (a dense poster) on the GPU box.
IMAGE_OCR_BUDGET_S = float(os.environ.get("SHINRAI_INGEST_IMAGE_OCR_BUDGET_S", "420") or 0)
#: Resolution a picture is cropped at. Measured on a poster whose embedded image is only 539 px wide: 400 dpi read 17 confident
#: lines (236 characters), 600 dpi read 18 (274) and the dates the lower resolution lost. The pixel cap below keeps it safe.
IMAGE_OCR_DPI = float(os.environ.get("SHINRAI_INGEST_IMAGE_OCR_DPI", "600") or 600)
#: No crop is asked for above this many pixels (the OCR server and the library both render it).
MAX_CROP_PIXELS = 12_000_000

# A bullet, a divider, an icon is not a picture of text.
MIN_WIDTH_PT = 36.0
MIN_HEIGHT_PT = 24.0
MIN_AREA_FRACTION = 0.004
# A picture this much of the page, behind a text layer that is already full, is a background, not a picture OF text.
BACKGROUND_FRACTION = 0.85
BACKGROUND_NATIVE_CHARS = 150
IMAGES_SCANNED_MAX_PAGES = 400
# The page's own OCR already read a picture when this many of its items sit inside it.
ALREADY_READ_ITEMS = 4

# Reliability gate. Real text in a picture reads at ~0.9+; the junk OCR makes of a photograph (a trophy shelf, a crowd) sits
# between 0.5 and 0.75.
ITEM_MIN_CONFIDENCE = 0.75
GATE_CONFIDENCE = 0.85
GATE_MIN_ITEMS = 2
LOGO_MIN_ALNUM = 6  # a single strong line this long is a banner or a logo


@dataclass(frozen=True)
class PageImage:
    page: int  # 0-based
    bbox: tuple[float, float, float, float]  # top-left canonical points (x0, y0, x1, y1)

    @property
    def area(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0]) * max(0.0, self.bbox[3] - self.bbox[1])


@dataclass(frozen=True)
class ReadItem:
    bbox: tuple[float, float, float, float]  # PAGE points, top-left canonical
    text: str
    confidence: float


@dataclass
class ImageRead:
    image: PageImage
    items: list[ReadItem] = field(default_factory=list)


@dataclass
class PassReport:
    found: int = 0
    read: int = 0
    truncated: bool = False
    unreachable: bool = False


def _alnum(text: str) -> str:
    return re.sub(r"[^0-9A-Za-zÀ-ɏ぀-ヿ一-鿿]", "", text)


def _squash(text: str) -> str:
    return _alnum(text).lower()


def list_page_images(data: bytes, native_chars: list[int] | None = None) -> list[PageImage]:
    """The pictures of a PDF worth reading, in page points (top-left). Fail-soft: [] when the PDF cannot be inspected."""
    try:
        doc = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001
        return []
    out: list[PageImage] = []
    try:
        for i in range(min(len(doc), IMAGES_SCANNED_MAX_PAGES)):
            page = doc[i]
            try:
                if page.get_rotation() != 0:
                    continue  # the crop below is in unrotated page space
                width, height = page.get_size()
                chars = native_chars[i] if native_chars and i < len(native_chars) else 0
                for obj in page.get_objects(filter=(pdfium_raw.FPDF_PAGEOBJ_IMAGE,)):
                    left, bottom, right, top = obj.get_bounds()
                    x0, x1 = max(0.0, left), min(width, right)
                    y0, y1 = max(0.0, height - top), min(height, height - bottom)
                    w, h = x1 - x0, y1 - y0
                    if w < MIN_WIDTH_PT or h < MIN_HEIGHT_PT or (w * h) < MIN_AREA_FRACTION * width * height:
                        continue
                    if (w * h) >= BACKGROUND_FRACTION * width * height and chars >= BACKGROUND_NATIVE_CHARS:
                        continue
                    out.append(PageImage(page=i, bbox=(x0, y0, x1, y1)))
            except Exception:  # noqa: BLE001
                continue
            finally:
                page.close()
    finally:
        doc.close()
    return out


def crop_pdf(doc: "pdfium.PdfDocument", image: PageImage, dpi: float) -> tuple[bytes, float] | None:
    """A one-page PDF holding ONLY the picture, as big in points as it is on the page; also the dpi it was rendered at.

    The page is the picture's own size in points and the raster is at `dpi`, so the library, asked for the same dpi, renders
    it 1:1 and every box it reports is in points relative to the picture's top-left corner.
    """
    x0, y0, x1, y1 = image.bbox
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return None
    effective = min(dpi, math.sqrt(MAX_CROP_PIXELS / (w * h)) * 72.0)
    page = doc[image.page]
    try:
        page_w, page_h = page.get_size()
        bitmap = page.render(scale=effective / 72.0, crop=(x0, page_h - y1, page_w - x1, y0))
        pil = bitmap.to_pil().convert("RGB")
    finally:
        page.close()
    if pil.width < 24 or pil.height < 24:
        return None
    buf = io.BytesIO()
    pil.save(buf, format="PDF", resolution=effective)
    return buf.getvalue(), effective


def reliable(items: list[ReadItem]) -> list[ReadItem]:
    """What a picture's reading may contribute. Empty unless the picture really holds text.

    A picture says something only if it has at least two confident lines, or one confident line long enough to be a banner or a
    logo; then only its items above the item floor are kept. A photograph's junk (0.5–0.75) never passes the gate.
    """
    strong = [i for i in items if i.confidence >= GATE_CONFIDENCE and len(_alnum(i.text)) >= 2]
    if len(strong) < GATE_MIN_ITEMS and not (len(strong) == 1 and len(_alnum(strong[0].text)) >= LOGO_MIN_ALNUM):
        return []
    return [i for i in items if i.confidence >= ITEM_MIN_CONFIDENCE and len(_alnum(i.text)) >= 2]


def read_images(
    images: list[PageImage],
    doc: "pdfium.PdfDocument",
    engine_for: Callable[[float], object],
    *,
    already_read: Callable[[PageImage], bool],
    is_unreachable: Callable[[BaseException], bool],
    clock: Callable[[], float] = time.monotonic,
) -> tuple[list[ImageRead], PassReport]:
    """Read the pictures, largest first, within the image and time budgets. Never raises."""
    report = PassReport(found=len(images))
    reads: list[ImageRead] = []
    ordered = sorted(images, key=lambda im: im.area, reverse=True)
    limit = IMAGE_OCR_MAX_IMAGES
    if limit <= 0 or not ordered:
        return reads, report
    if len(ordered) > limit:
        report.truncated = True
    deadline = clock() + IMAGE_OCR_BUDGET_S
    for image in ordered[:limit]:
        if clock() >= deadline:
            report.truncated = True
            break
        if already_read(image):
            continue
        try:
            cropped = crop_pdf(doc, image, IMAGE_OCR_DPI)
            if cropped is None:
                continue
            pdf_bytes, dpi = cropped
            with tempfile.TemporaryDirectory(prefix="shinrai-image-") as td:
                path = Path(td) / "image.pdf"
                path.write_bytes(pdf_bytes)
                result = engine_for(dpi).parse(path)
        except Exception as exc:  # noqa: BLE001
            if is_unreachable(exc):
                report.unreachable = True
                break  # the server is gone: say so once, do not ask for every picture
            continue
        report.read += 1
        if not result.pages:
            continue
        x0, y0 = image.bbox[0], image.bbox[1]
        items = [
            ReadItem(
                bbox=(x0 + it.x, y0 + it.y, x0 + it.x + it.width, y0 + it.y + it.height),
                text=scrub_nul(it.text or "").strip(),
                confidence=float(it.confidence) if it.confidence is not None else 1.0,
            )
            for it in (result.pages[0].text_items or [])
            if (it.text or "").strip()
        ]
        kept = reliable(items)
        if kept:
            reads.append(ImageRead(image=image, items=kept))
    return reads, report


#: Pictures smaller than this (either side, in pixels) are bullets, icons, spacers: not worth a trip to the OCR server.
MIN_IMAGE_PIXELS = 48


class OfficeImageReader:
    """Reads the pictures embedded in ONE Word / Excel / PowerPoint file, within the same budgets as the PDF pass.

    Created per document (the budgets are per document). `__call__(blob)` → the text the picture reliably holds, as lines
    ("" for a photograph, an icon, a blank). `report` says how many were read, whether the budget cut it short, and whether
    the OCR server went away (the document is then flagged so it is read again when OCR is back).
    """

    def __init__(
        self,
        engine_for: Callable[[float], object],
        is_unreachable: Callable[[BaseException], bool],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._engine_for = engine_for
        self._is_unreachable = is_unreachable
        self._clock = clock
        self._deadline = clock() + IMAGE_OCR_BUDGET_S
        self.report = PassReport()
        self._dead = False

    def __call__(self, blob: bytes) -> str:
        if self._dead or IMAGE_OCR_MAX_IMAGES <= 0:
            return ""
        try:
            pil = PIL.Image.open(io.BytesIO(blob))
            pil.load()
            pil = pil.convert("RGB")
        except Exception:  # noqa: BLE001
            return ""  # a format the library cannot decode (an EMF, a corrupt file): not an error for the document
        if pil.width < MIN_IMAGE_PIXELS or pil.height < MIN_IMAGE_PIXELS:
            return ""
        self.report.found += 1
        if self.report.read >= IMAGE_OCR_MAX_IMAGES or self._clock() >= self._deadline:
            self.report.truncated = True
            return ""
        dpi = IMAGE_OCR_DPI
        if pil.width * pil.height > MAX_CROP_PIXELS:
            shrink = math.sqrt(MAX_CROP_PIXELS / (pil.width * pil.height))
            pil = pil.resize((max(1, int(pil.width * shrink)), max(1, int(pil.height * shrink))), PIL.Image.LANCZOS)
        buf = io.BytesIO()
        # 1 pixel = 72/dpi points: the library, asked for the same dpi, renders it back 1:1.
        pil.save(buf, format="PDF", resolution=dpi)
        try:
            with tempfile.TemporaryDirectory(prefix="shinrai-image-") as td:
                path = Path(td) / "image.pdf"
                path.write_bytes(buf.getvalue())
                result = self._engine_for(dpi).parse(path)
        except Exception as exc:  # noqa: BLE001
            if self._is_unreachable(exc):
                self.report.unreachable = True
                self._dead = True
            return ""
        self.report.read += 1
        if not result.pages:
            return ""
        items = [
            ReadItem(
                bbox=(it.x, it.y, it.x + it.width, it.y + it.height),
                text=scrub_nul(it.text or "").strip(),
                confidence=float(it.confidence) if it.confidence is not None else 1.0,
            )
            for it in (result.pages[0].text_items or [])
            if (it.text or "").strip()
        ]
        return "\n".join(_lines(reliable(items)))


def _lines(items: list[ReadItem]) -> list[str]:
    """Items grouped into lines (top to bottom, left to right within a line)."""
    ordered = sorted(items, key=lambda i: (i.bbox[1] + i.bbox[3]) / 2)
    rows: list[list[ReadItem]] = []
    for item in ordered:
        cy = (item.bbox[1] + item.bbox[3]) / 2
        h = max(1.0, item.bbox[3] - item.bbox[1])
        if rows:
            last = rows[-1]
            ly = sum((i.bbox[1] + i.bbox[3]) / 2 for i in last) / len(last)
            lh = min(max(1.0, i.bbox[3] - i.bbox[1]) for i in last)
            if abs(cy - ly) <= 0.5 * min(h, lh):
                last.append(item)
                continue
        rows.append([item])
    return [" ".join(i.text for i in sorted(row, key=lambda i: i.bbox[0])) for row in rows]


def page_block(reads: list[ImageRead], native_text: str) -> tuple[str, list[ReadItem]]:
    """The text to append to a page and the items it was made of: pictures in reading order, minus what the text layer says.

    An item whose text (5+ characters, ignoring spacing and case) already appears in the page's own text is dropped — a
    screenshot of a slide whose text is also in the layer must not be indexed twice.
    """
    native = _squash(native_text)
    blocks: list[str] = []
    kept_all: list[ReadItem] = []
    for read in sorted(reads, key=lambda r: (r.image.bbox[1], r.image.bbox[0])):
        kept = [i for i in read.items if not (len(_squash(i.text)) >= 5 and _squash(i.text) in native)]
        if not kept:
            continue
        kept_all.extend(kept)
        blocks.append("\n".join(_lines(kept)))
    return "\n\n".join(blocks), kept_all
