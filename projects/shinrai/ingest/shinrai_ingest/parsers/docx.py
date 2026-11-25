"""DOCX → ParsedDocument via python-docx (native; no LibreOffice funnel).

The TEXT lane for ``.docx``. Walks the document body in reading order
(paragraphs + tables, opening content controls) so Japanese text and structure
survive instead of being flattened through LO→PDF→OCR. Beyond the body it reads
what a formatted report, a contract or a paper actually uses and the first
version ignored: TEXT BOXES (right after the paragraph that holds them, once —
Word writes each twice), HEADERS and FOOTERS (once, however many sections repeat
them), FOOTNOTES and ENDNOTES, and the text printed in PICTURES (through the
shared OCR image reader, right after the paragraph that holds the picture).

Fail-closed: an unreadable ``.docx`` raises ``GuardRejection(422)`` — we never
silently fall back to another engine, which would mask a corrupt upload.
bbox is null (office docs have no rendered page; INGEST-PLAN TRUST law).
"""
from __future__ import annotations

import hashlib
import io
import re
from typing import Callable

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.sections import HeadingMarker, build_sections
from shinrai_ingest.types import ParsedDocument, StructuredTable, TextSegment

# The chunker splits paragraphs on a blank line (``\n\s*\n``); joining logical
# blocks with a blank line keeps each block a chunkable paragraph.
BLOCK_JOIN = "\n\n"

_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_V = "urn:schemas-microsoft-com:vml"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NEAR_BLOCKS = 6  # a picture's text is compared with the blocks just before it


def _squash(text: str) -> str:
    return re.sub(r"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]", "", text.lower())


def _in_fallback(el) -> bool:
    """Word writes a text box / a picture twice: a modern `mc:Choice` and a legacy `mc:Fallback` — read only the first."""
    return any(anc.tag == f"{{{_MC}}}Fallback" for anc in el.iterancestors())


def _iter_blocks(parent_elm, parent):
    """Body-level paragraphs and tables in order, opening content controls (`w:sdt`) wherever they wrap blocks."""
    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)
        elif child.tag == qn("w:sdt"):
            content = child.find(qn("w:sdtContent"))
            if content is not None:
                yield from _iter_blocks(content, parent)


def _paragraph_text(p_elm) -> str:
    """A paragraph's CURRENT text, in document order: tracked insertions, content controls and smart tags included,
    tracked deletions, text boxes and the legacy fallback copy of a drawing excluded (python-docx's `.text` skips `<w:ins>`)."""
    skip = {qn("w:del"), qn("w:txbxContent"), f"{{{_MC}}}Fallback"}
    out: list[str] = []
    for el in p_elm.iter(qn("w:t"), qn("w:tab"), qn("w:br"), qn("w:cr")):
        if any(a.tag in skip for a in el.iterancestors()):
            continue
        if el.tag == qn("w:t"):
            out.append(el.text or "")
        elif el.tag == qn("w:tab"):
            out.append(chr(9))
        elif el.get(qn("w:type")) in (None, "textWrapping", "clear"):
            out.append(chr(10))
    return "".join(out)


def _text_box_lines(p_elm) -> list[str]:
    out: list[str] = []
    for box in p_elm.iter(qn("w:txbxContent")):
        if _in_fallback(box):
            continue
        for para in box.iter(qn("w:p")):
            text = "".join(t.text or "" for t in para.iter(qn("w:t"))).strip()
            if text:
                out.append(text)
    return out


def _picture_rids(p_elm) -> list[str]:
    rids: list[str] = []
    for blip in p_elm.iter(f"{{{_A}}}blip"):
        rid = blip.get(f"{{{_R}}}embed")
        if rid and not _in_fallback(blip):
            rids.append(rid)
    for img in p_elm.iter(f"{{{_V}}}imagedata"):
        rid = img.get(f"{{{_R}}}id")
        if rid and not _in_fallback(img):
            rids.append(rid)
    return rids


def _note_lines(doc, partname: str, tag: str) -> list[str]:
    """Footnotes / endnotes (`word/footnotes.xml`, `word/endnotes.xml`), the separator pseudo-notes left out."""
    from lxml import etree

    try:
        for part in doc.part.package.iter_parts():
            if str(part.partname).lower() != partname:
                continue
            # Attacker-supplied XML (a mail attachment): no DTD, no entities, no network, whatever the libxml2 default is.
            root = etree.fromstring(
                part.blob,
                parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False),
            )
            out: list[str] = []
            for note in root.iter(qn(tag)):
                if note.get(qn("w:type")) in {"separator", "continuationSeparator", "continuationNotice"}:
                    continue
                for para in note.iter(qn("w:p")):
                    text = "".join(t.text or "" for t in para.iter(qn("w:t"))).strip()
                    if text:
                        out.append(text)
            return out
    except Exception:  # noqa: BLE001
        pass
    return []


def _header_footer_lines(doc) -> list[str]:
    """Header and footer text, each distinct line once however many sections repeat it."""
    seen: set[str] = set()
    out: list[str] = []
    for section in doc.sections:
        for part in (
            section.header, section.first_page_header, section.even_page_header,
            section.footer, section.first_page_footer, section.even_page_footer,
        ):
            try:
                if part.is_linked_to_previous:
                    continue
                for para in part.paragraphs:
                    text = (para.text or "").strip()
                    if text and text not in seen:
                        seen.add(text)
                        out.append(text)
            except Exception:  # noqa: BLE001
                continue
    return out


def _cell_text(text: str | None) -> str:
    """One table cell → single clean line (internal breaks collapse to spaces
    so the tab-separated row structure survives)."""
    return scrub_nul((text or "").strip()).replace("\n", " ").replace("\t", " ")


def _heading_level(paragraph: Paragraph) -> int | None:
    """A docx heading paragraph's level from its style name (deterministic):
    ``Heading 1``..``Heading 9`` → 1..9; ``Title`` → 1. Non-heading → None."""
    style = getattr(getattr(paragraph, "style", None), "name", "") or ""
    if style.startswith("Heading "):
        try:
            return int(style.split()[-1])
        except ValueError:
            return None
    if style == "Title":
        return 1
    return None


class DocxParser:
    """interfaces.TextParser for ``.docx`` (python-docx, MIT).

    `image_reader_factory` makes one reader per document (the OCR budgets are per document): a callable `bytes -> str` with
    a `.report` (adapters/image_text.OfficeImageReader). None = pictures are not read.
    """

    def __init__(self, image_reader_factory: Callable[[], object] | None = None) -> None:
        self._factory = image_reader_factory

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        try:
            doc = Document(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001 — any read error is a bad upload
            raise GuardRejection(
                422,
                "could not read the .docx file",
                "docx ファイルを読み込めませんでした",
            ) from exc

        reader = self._factory() if self._factory else None
        read_cache: dict[str, str] = {}
        any_picture_text = False
        blocks: list[str] = []
        markers: list[HeadingMarker] = []
        tables: list[StructuredTable] = []
        pos = 0  # running char offset into the BLOCK_JOIN-joined text

        def add_block(text: str) -> int:
            """Append one block; returns its start offset (BLOCK_JOIN precedes every block after the first)."""
            nonlocal pos
            if blocks:
                pos += len(BLOCK_JOIN)
            start = pos
            blocks.append(text)
            pos += len(text)
            return start

        def picture_text(p_elm) -> str:
            """What the pictures of this paragraph say that the text next to them does not (read once per distinct image)."""
            nonlocal any_picture_text
            if reader is None:
                return ""
            lines: list[str] = []
            for rid in _picture_rids(p_elm):
                try:
                    blob = doc.part.related_parts[rid].blob
                except Exception:  # noqa: BLE001
                    continue  # a linked picture, not an embedded one
                key = hashlib.sha1(blob).hexdigest()
                if key not in read_cache:
                    read_cache[key] = reader(blob) or ""
                near = _squash("\n".join(blocks[-_NEAR_BLOCKS:]))
                lines.extend(
                    ln
                    for ln in read_cache[key].split("\n")
                    if ln.strip() and not (len(_squash(ln)) >= 5 and _squash(ln) in near)
                )
            if lines:
                any_picture_text = True
            return "\n".join(lines)

        for elem in _iter_blocks(doc.element.body, doc._body):
            if isinstance(elem, Paragraph):
                t = scrub_nul(_paragraph_text(elem._p).strip())
                if t:
                    block_start = add_block(t)
                    level = _heading_level(elem)
                    if level is not None:
                        markers.append(HeadingMarker(block_start, level, t))
                for box in _text_box_lines(elem._p):
                    add_block(scrub_nul(box))
                pic = picture_text(elem._p)
                if pic:
                    add_block(scrub_nul(pic))
            elif isinstance(elem, Table):
                grid: list[list[str]] = []
                rows: list[str] = []
                for row in elem.rows:
                    cells = [_cell_text(c.text) for c in row.cells]
                    grid.append(cells)
                    if any(cells):
                        rows.append("\t".join(cells))
                if rows:
                    add_block("\n".join(rows))
                    tables.append(
                        StructuredTable(
                            table_index=len(tables),
                            page_number=1,
                            rows=grid,
                            row_count=len(grid),
                            column_count=max((len(r) for r in grid), default=0),
                            header_rows=[list(grid[0])] if grid else [],
                            col_labels=[str(c) for c in (grid[0] if grid else [])],
                            markdown="",
                            raw_text="",
                        )
                    )

        # What sits outside the body: headers and footers (once), footnotes, endnotes.
        for line in _header_footer_lines(doc):
            add_block(scrub_nul(line))
        for line in _note_lines(doc, "/word/footnotes.xml", "w:footnote") + _note_lines(doc, "/word/endnotes.xml", "w:endnote"):
            add_block(scrub_nul(line))

        text = BLOCK_JOIN.join(blocks)
        # A docx has no reliable page boundaries (Word paginates at render
        # time) — treat the whole document as one logical page so chunks
        # resolve to page 1 rather than a null span.
        segments = (
            [TextSegment(kind="page", index=0, char_start=0, char_end=len(text))]
            if text
            else []
        )
        sections = build_sections(markers, len(text), page_segments=segments)
        meta: dict = {"parser": "python-docx", "blocks": len(blocks), "headings": len(markers)}
        if reader is not None:
            meta.update(
                pictures_found=reader.report.found,
                pictures_read=reader.report.read,
                image_ocr_truncated=reader.report.truncated,
            )
            if reader.report.unreachable:
                meta["ocr_unavailable"] = True
        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="office",
            page_count=1 if text else None,
            ocr_used=any_picture_text,
            sections=sections,
            tables=tables,
            parser_meta=meta,
        )
