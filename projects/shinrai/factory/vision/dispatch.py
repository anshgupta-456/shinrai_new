"""Input classifier for FACTORY Pipeline A.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

_DRAWING_KEYWORDS = re.compile(
    r"寸法|図面|展開|曲げ|板金|φ|Φ|ø|Ø|見積|部品|"
    r"\bdrawing\b|\bdimension\b|\bmm\b|\bin\b|title\s*block",
    re.IGNORECASE,
)
_PHOTO_KEYWORDS = re.compile(
    r"\bphoto\b|\bcamera\b|\bjpeg\b|\bselfie\b",
    re.IGNORECASE,
)


class InputKind(str, Enum):
    SCANNED_DRAWING = "scanned_drawing"
    VECTOR_PDF = "vector_pdf"
    PHOTO = "photo"
    UNKNOWN = "unknown"


@dataclass
class DispatchResult:
    kind: InputKind
    confidence: float
    signals: list[str]


def classify_input(
    path: Path,
    *,
    ocr_text: str = "",
    page_count: int = 1,
) -> DispatchResult:
    """Classify uploaded input for pipeline routing."""
    signals: list[str] = []
    suffix = path.suffix.lower()
    text = ocr_text or ""

    if suffix in {".jpg", ".jpeg", ".webp"} and not _DRAWING_KEYWORDS.search(text):
        if _PHOTO_KEYWORDS.search(text) or len(text.strip()) < 40:
            # Sparse text and NO text are different findings. A short OCR result is
            # evidence about the page; an empty one usually means OCR has not run yet,
            # and "we looked and found little" was being scored the same 0.85 as
            # "we never looked" — on a .jpg engineering scan, the most common way to
            # have no OCR text is to be classified before OCR, not to be a photograph.
            # The verdict stands (routing is unchanged), but it stops claiming a
            # confidence it has not earned.
            if not text.strip():
                signals.append("photo_extension_no_ocr_text")
                return DispatchResult(kind=InputKind.PHOTO, confidence=0.3, signals=signals)
            signals.append("photo_extension_sparse_text")
            return DispatchResult(kind=InputKind.PHOTO, confidence=0.85, signals=signals)

    if suffix == ".pdf":
        if len(text.strip()) > 400 and not re.search(r"<PAGE>", text, re.I):
            signals.append("dense_text_layer")
            if _DRAWING_KEYWORDS.search(text):
                signals.append("drawing_keywords")
                return DispatchResult(
                    kind=InputKind.VECTOR_PDF, confidence=0.78, signals=signals
                )
        signals.append("pdf_raster_default")
        return DispatchResult(
            kind=InputKind.SCANNED_DRAWING,
            confidence=0.82 if _DRAWING_KEYWORDS.search(text) else 0.65,
            signals=signals,
        )

    if suffix in {".png", ".tif", ".tiff", ".bmp"}:
        signals.append("raster_image")
        if _DRAWING_KEYWORDS.search(text):
            signals.append("drawing_keywords")
            return DispatchResult(
                kind=InputKind.SCANNED_DRAWING, confidence=0.8, signals=signals
            )
        if page_count == 1 and len(text.strip()) < 20:
            signals.append("sparse_ocr")
            return DispatchResult(kind=InputKind.PHOTO, confidence=0.7, signals=signals)
        return DispatchResult(kind=InputKind.SCANNED_DRAWING, confidence=0.72, signals=signals)

    if _DRAWING_KEYWORDS.search(text):
        signals.append("drawing_keywords")
        return DispatchResult(kind=InputKind.SCANNED_DRAWING, confidence=0.6, signals=signals)

    signals.append("fallback_unknown")
    return DispatchResult(kind=InputKind.UNKNOWN, confidence=0.4, signals=signals)
