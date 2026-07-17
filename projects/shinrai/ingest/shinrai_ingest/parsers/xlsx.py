"""XLSX → ParsedDocument via openpyxl (native; no LibreOffice funnel).

Each worksheet becomes one page (a ``kind="page"`` segment, 0-based index →
1-based page in the chunker), prefixed with the sheet title so retrieval can
find "which sheet". Cells are read with ``data_only=True`` (cached computed
values) and rendered as tab-separated rows. read_only streaming keeps large
workbooks inside the memory budget.

Fail-closed on an unreadable workbook; bbox null (no rendered page).
"""
from __future__ import annotations

import io
from datetime import date, datetime, time

from openpyxl import load_workbook

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.types import ParsedDocument, Section, TextSegment

SHEET_JOIN = "\n\n"


def _fmt(value: object) -> str:
    """Cell value → text. Dates/numbers/bools formatted deterministically;
    None (blank / uncached formula) → empty string."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, float):
        # trim float noise but keep integers integer-looking
        return f"{value:g}"
    return scrub_nul(str(value)).replace("\n", " ").replace("\t", " ")


class XlsxParser:
    """interfaces.TextParser for ``.xlsx`` (openpyxl, MIT)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            raise GuardRejection(
                422,
                "could not read the .xlsx file",
                "xlsx ファイルを読み込めませんでした",
            ) from exc

        sheet_texts: list[str] = []
        sheet_names: list[str] = []
        try:
            for ws in wb.worksheets:
                rows: list[str] = []
                for row in ws.iter_rows(values_only=True):
                    cells = [_fmt(v) for v in row]
                    # trim trailing blanks (keep interior blanks for alignment)
                    while cells and cells[-1] == "":
                        cells.pop()
                    if any(c for c in cells):
                        rows.append("\t".join(cells))
                if rows:
                    title = scrub_nul(str(ws.title or "")).strip()
                    body = "\n".join(rows)
                    sheet_texts.append(f"# {title}\n{body}" if title else body)
                    sheet_names.append(title)
        finally:
            wb.close()

        # combined text with exact per-sheet page-segment offsets (same
        # accounting the LiteParse/pptx lanes use for PAGE_JOIN).
        segments: list[TextSegment] = []
        sections: list[Section] = []
        parts: list[str] = []
        pos = 0
        for i, sheet_text in enumerate(sheet_texts):
            if i > 0:
                pos += len(SHEET_JOIN)
            segments.append(
                TextSegment(kind="page", index=i, char_start=pos, char_end=pos + len(sheet_text))
            )
            # each sheet is a flat top-level section (its title is the path);
            # exact span = the sheet's own text range, page = the sheet number.
            sections.append(
                Section(
                    section_id=f"s{i}",
                    parent_id=None,
                    level=1,
                    heading=sheet_names[i],
                    section_path=sheet_names[i],
                    char_start=pos,
                    char_end=pos + len(sheet_text),
                    page_start=i + 1,
                    page_end=i + 1,
                )
            )
            parts.append(sheet_text)
            pos += len(sheet_text)
        text = SHEET_JOIN.join(parts)

        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="office",
            page_count=len(sheet_texts) if sheet_texts else None,
            ocr_used=False,
            sections=sections,
            parser_meta={"parser": "openpyxl", "sheets": sheet_names},
        )
