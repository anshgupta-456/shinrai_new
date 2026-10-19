# shinrai-ingest — ORIGINAL-preview lane (POST /preview).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Convert stored original-file bytes into structured preview blocks: a
# FAITHFUL "original" view (paragraphs + REAL tables), not flat extracted
# text. Modeled EXACTLY on internal-rag's office_preview @ 8b90cc7 —
# python-docx / openpyxl / csv stdlib direct (NO LibreOffice).
#
# Returns escaped text + table rows only — never raw HTML — so the FE can
# render safely. Caps mirror internal-rag: 200 blocks, 100 rows, 30 cols,
# 500 chars/cell. Heavy parses run in a threadpool from server.py (C3).
from __future__ import annotations

import csv
import io
import logging
from pathlib import Path
from typing import Literal

from shinrai_ingest.text_decode import decode_text

logger = logging.getLogger("shinrai-ingest")

PreviewBlockKind = Literal["paragraph", "table", "sheet_heading"]

# ext (lower, no dot) → preview_kind. Office/text family only; everything
# else (pdf/images/binary) → "unsupported" (the FE keeps its own renderer).
_EXT_TO_KIND: dict[str, str] = {
    "docx": "docx",
    "xlsx": "xlsx",
    "pptx": "pptx",
    "csv": "csv",
    "txt": "text",
    "md": "text",
    "markdown": "text",
}

# Caps lifted verbatim from internal-rag office_preview (the DoS ceiling).
MAX_PREVIEW_CHARS = 500_000
MAX_BLOCKS = 200
MAX_ROWS_PER_TABLE = 100
MAX_COLUMNS = 30
MAX_CELL_CHARS = 500


def resolve_preview_kind(filename: str) -> str:
    ext = Path(filename).suffix.lstrip(".").lower()
    return _EXT_TO_KIND.get(ext, "unsupported")


def _cap_rows(rows: list[list[str]]) -> list[list[str]]:
    return [
        [cell[:MAX_CELL_CHARS] for cell in row[:MAX_COLUMNS]]
        for row in rows[:MAX_ROWS_PER_TABLE]
    ]


def _block(
    kind: PreviewBlockKind,
    *,
    text: str | None = None,
    rows: list[list[str]] | None = None,
) -> dict:
    b: dict = {"kind": kind}
    if text is not None:
        b["text"] = text
    if rows is not None:
        b["rows"] = rows
    return b


def preview_docx(data: bytes) -> list[dict]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    blocks: list[dict] = []
    for elem in doc.iter_inner_content():
        if len(blocks) >= MAX_BLOCKS:
            break
        if isinstance(elem, Paragraph):
            t = elem.text.strip()
            if t:
                blocks.append(_block("paragraph", text=t[:MAX_CELL_CHARS]))
        elif isinstance(elem, Table):
            rows: list[list[str]] = []
            for row in elem.rows:
                cells = [c.text.strip() for c in row.cells]
                rows.append(cells)
            if rows:
                blocks.append(_block("table", rows=_cap_rows(rows)))
    return blocks


def preview_xlsx(data: bytes) -> list[dict]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks: list[dict] = []
    try:
        for ws in wb.worksheets:
            if len(blocks) >= MAX_BLOCKS:
                break
            blocks.append(_block("sheet_heading", text=ws.title))
            if len(blocks) >= MAX_BLOCKS:
                break
            rows: list[list[str]] = []
            for row in ws.iter_rows(values_only=True):
                vals = [str(v) if v is not None else "" for v in row]
                if any(v != "" for v in vals):
                    rows.append(vals)
            if rows:
                blocks.append(_block("table", rows=_cap_rows(rows)))
    finally:
        wb.close()
    return blocks


def preview_csv(data: bytes) -> list[dict]:
    decoded = decode_text(data)
    reader = csv.reader(io.StringIO(decoded))
    rows = [r for r in reader if any(c.strip() for c in r)]
    if rows:
        return [_block("table", rows=_cap_rows(rows))]
    return []


def preview_text(data: bytes) -> list[dict]:
    text = decode_text(data).strip()
    if len(text) > MAX_PREVIEW_CHARS:
        text = text[:MAX_PREVIEW_CHARS]
    if text:
        return [_block("paragraph", text=text)]
    return []


def preview_pptx(data: bytes) -> list[dict]:
    """Extract slide text + tables from pptx for the 'Original' viewer.
    Fail-soft to [] (unsupported) so we never 500 the preview."""
    try:
        from pptx import Presentation
    except Exception:  # noqa: BLE001
        return []
    try:
        prs = Presentation(io.BytesIO(data))
        blocks: list[dict] = []
        for slide in prs.slides:
            if len(blocks) >= MAX_BLOCKS:
                break
            texts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for p in shape.text_frame.paragraphs:
                        t = (p.text or "").strip()
                        if t:
                            texts.append(t)
                if shape.has_table:
                    for row in shape.table.rows:
                        cells = [(c.text or "").strip() for c in row.cells]
                        if any(cells):
                            texts.append(" | ".join(cells))
            if texts:
                blocks.append(_block("paragraph", text="\n".join(texts)[:MAX_CELL_CHARS]))
        return blocks
    except Exception:  # noqa: BLE001
        logger.warning("pptx preview failed", exc_info=True)
        return []


def generate_preview(data: bytes, filename: str) -> tuple[str, list[dict]]:
    """(preview_kind, blocks). Office/text family → structured blocks;
    anything else (pdf/images/binary) → ("unsupported", []). Per-kind parse
    failures fail-soft to ("unsupported", []) — /preview never 500s."""
    kind = resolve_preview_kind(filename)
    try:
        if kind == "docx":
            return kind, preview_docx(data)
        if kind == "xlsx":
            return kind, preview_xlsx(data)
        if kind == "pptx":
            return kind, preview_pptx(data)
        if kind == "csv":
            return kind, preview_csv(data)
        if kind == "text":
            return kind, preview_text(data)
    except Exception:  # noqa: BLE001 — fail-soft: a corrupt office doc != 500
        logger.warning("preview parse failed kind=%s", kind, exc_info=True)
        return "unsupported", []
    return "unsupported", []
