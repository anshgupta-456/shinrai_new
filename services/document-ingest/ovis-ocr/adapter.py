from __future__ import annotations

import io
import os
import re
from contextlib import contextmanager
from typing import Iterator

from PIL import Image

MAX_PAGES = int(os.environ.get("OVIS_OCR_MAX_PAGES", "60"))
PDF_DPI = int(os.environ.get("OVIS_OCR_PDF_DPI", "200"))
MIN_PIXELS = 448 * 448
MAX_PIXELS = 2880 * 2880

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_IMAGE_TAG = re.compile(r'<img\s+src="images/bbox_[^"]+\.jpg"\s*/?>', re.IGNORECASE)
_TRAILING_REPEAT = re.compile(r"(.{20,200}?)(?:\1){3,}$", re.DOTALL)


def clean_markdown(markdown: str) -> str:
    value = _IMAGE_TAG.sub("", markdown or "")
    value = _TRAILING_REPEAT.sub(r"\1", value.strip())
    value = re.sub(r"[ \t]+\n", "\n", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def page_markdown(pages: list[str]) -> str:
    cleaned = [clean_markdown(page) for page in pages]
    return "\n".join(f"<PAGE>\n{page}" for page in cleaned if page)


def normalize_image(image: Image.Image) -> Image.Image:
    image = image.convert("RGB")
    width, height = image.size
    pixels = width * height
    if pixels > MAX_PIXELS:
        scale = (MAX_PIXELS / pixels) ** 0.5
        image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))
    elif pixels < MIN_PIXELS:
        scale = (MIN_PIXELS / max(pixels, 1)) ** 0.5
        image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))
    return image


@contextmanager
def decoded_pages(data: bytes, filename: str) -> Iterator[list[Image.Image]]:
    lower = filename.lower()
    pages: list[Image.Image] = []
    try:
        if lower.endswith(".pdf"):
            import fitz

            document = fitz.open(stream=data, filetype="pdf")
            try:
                if document.page_count > MAX_PAGES:
                    raise ValueError(f"document exceeds {MAX_PAGES} pages")
                matrix = fitz.Matrix(PDF_DPI / 72, PDF_DPI / 72)
                for page_number in range(document.page_count):
                    pixmap = document.load_page(page_number).get_pixmap(matrix=matrix, alpha=False)
                    pages.append(normalize_image(Image.open(io.BytesIO(pixmap.tobytes("png")))))
            finally:
                document.close()
        else:
            ext = os.path.splitext(lower)[1]
            if ext not in _IMAGE_EXTS:
                raise ValueError("unsupported document type")
            pages.append(normalize_image(Image.open(io.BytesIO(data))))
        if not pages:
            raise ValueError("document has no pages")
        yield pages
    finally:
        for page in pages:
            page.close()
