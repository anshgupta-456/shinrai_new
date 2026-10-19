"""PPTX → ParsedDocument via python-pptx (native; no LibreOffice funnel).

Each slide is one page. Everything a slide holds is read, in shape order: text frames and tables — including those inside GROUPS of
shapes (nested to any depth) — a chart's title, categories, series and values, SmartArt (its words live in a diagram data part, not in a
text frame), the text printed in PICTURES (through the shared OCR image reader), and finally the slide's SPEAKER NOTES. The first
version read top-level text frames and tables only: measured on a real 31-slide deck, every speaker note (189 of 1,503 words) never
reached the index, and a deck is the document where groups, charts, diagrams and screenshots are normal.

bbox is a placeholder (slide-normalized); page + content match still anchors a citation to its slide.
"""
from __future__ import annotations

import hashlib
import html
import io
import re
from typing import Callable

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from shinrai_ingest.parsers.xlsx import format_number
from shinrai_ingest.guards import scrub_nul
from shinrai_ingest.types import LayoutRegion, ParsedDocument, TextSegment

PAGE_JOIN = "\n\n"
MAX_REGIONS = 20_000
MAX_CHART_POINTS = 200
_A_T = re.compile(r"<a:t(?:\s[^>]*)?>([^<]*)</a:t>")


def _squash(text: str) -> str:
    return re.sub(r"[^0-9a-z぀-ヿ一-鿿]", "", text.lower())


def _shapes(shapes):
    """Every shape of a slide, groups (nested to any depth) opened up, in z-order."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shapes(shape.shapes)
        else:
            yield shape


def _chart_lines(chart) -> list[str]:
    lines: list[str] = []
    try:
        if chart.has_title and chart.chart_title.has_text_frame:
            title = (chart.chart_title.text_frame.text or "").strip()
            if title:
                lines.append(title)
    except Exception:  # noqa: BLE001
        pass
    try:
        for plot in chart.plots:
            categories = [str(c) for c in plot.categories]
            for series in plot.series:
                values = list(series.values)
                pairs = [f"{c}: {format_number(float(v))}" if isinstance(v, (int, float)) and not isinstance(v, bool) else f"{c}: {v}" for c, v in zip(categories, values)]
                head = f"{series.name}: " if series.name else ""
                if pairs:
                    lines.append(head + "; ".join(pairs[:MAX_CHART_POINTS]))
                elif head:
                    lines.append(head.rstrip(": "))
    except Exception:  # noqa: BLE001
        pass
    return lines


def _smartart_lines(slide) -> list[str]:
    """Words in the slide's SmartArt diagrams (the diagram DATA part), in order, without repeats."""
    out: list[str] = []
    try:
        for rel in slide.part.rels.values():
            if rel.is_external or not str(rel.reltype).endswith("/diagramData"):
                continue
            xml = rel.target_part.blob.decode("utf8", "ignore")
            for raw in _A_T.findall(xml):
                text = html.unescape(raw).strip()
                if text and (not out or out[-1] != text):
                    out.append(text)
    except Exception:  # noqa: BLE001
        pass
    return out


def _table_lines(table) -> list[str]:
    lines: list[str] = []
    for row in table.rows:
        cells = [(c.text or "").strip() for c in row.cells]
        if any(cells):
            lines.append(" | ".join(cells))
    return lines


class PptxParser:
    """interfaces.TextParser for ``.pptx`` (python-pptx, MIT).

    `image_reader_factory` makes one reader per document (the OCR budgets are per document): a callable `bytes -> str`
    with a `.report` (adapters/image_text.OfficeImageReader). None = pictures are not read.
    """

    def __init__(self, image_reader_factory: Callable[[], object] | None = None) -> None:
        self._factory = image_reader_factory

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        prs = Presentation(io.BytesIO(data))
        reader = self._factory() if self._factory else None
        read_cache: dict[str, str] = {}
        any_picture_text = False

        parts: list[str] = []
        segments: list[TextSegment] = []
        regions: list[LayoutRegion] = []
        pos = 0
        for si, slide in enumerate(prs.slides):
            lines: list[str] = []
            for shape in _shapes(slide.shapes):
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        t = (para.text or "").strip()
                        if t:
                            lines.append(t)
                if getattr(shape, "has_table", False) and shape.has_table:
                    lines.extend(_table_lines(shape.table))
                if getattr(shape, "has_chart", False) and shape.has_chart:
                    lines.extend(_chart_lines(shape.chart))
                if reader is not None:
                    blob = None
                    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or hasattr(shape, "image"):
                        try:
                            blob = shape.image.blob
                        except Exception:  # noqa: BLE001
                            blob = None  # a linked picture, or not a picture after all
                    if blob:
                        key = hashlib.sha1(blob).hexdigest()
                        if key not in read_cache:
                            read_cache[key] = reader(blob) or ""
                        seen = _squash("\n".join(lines))
                        fresh = [
                            ln
                            for ln in read_cache[key].split("\n")
                            if ln.strip() and not (len(_squash(ln)) >= 5 and _squash(ln) in seen)
                        ]
                        if fresh:
                            lines.extend(fresh)
                            any_picture_text = True
            lines.extend(_smartart_lines(slide))
            body = "\n".join(lines)
            notes = ""
            try:
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
                    notes = (slide.notes_slide.notes_text_frame.text or "").strip()
            except Exception:  # noqa: BLE001
                notes = ""
            page_text = scrub_nul(f"{body}\n\n{notes}" if notes and body else (body or notes))
            if si > 0:
                pos += len(PAGE_JOIN)
            segments.append(TextSegment(kind="page", index=si, char_start=pos, char_end=pos + len(page_text)))
            parts.append(page_text)
            pos += len(page_text)

            if page_text.strip() and len(regions) < MAX_REGIONS:
                regions.append(
                    LayoutRegion(
                        region_index=len(regions),
                        element_type="text",
                        page_number=si + 1,
                        bbox=[0, 0, 1000, 1000],
                        content=page_text[:300],
                    )
                )

        meta: dict = {"parser": "python-pptx", "slides": len(prs.slides)}
        if reader is not None:
            report = reader.report
            meta.update(
                pictures_found=report.found,
                pictures_read=report.read,
                image_ocr_truncated=report.truncated,
            )
            if report.unreachable:
                meta["ocr_unavailable"] = True
        return ParsedDocument(
            text=PAGE_JOIN.join(parts),
            segments=segments,
            source_kind="office",
            page_count=len(prs.slides),
            ocr_used=any_picture_text,
            layout_regions=regions,
            parser_meta=meta,
        )
