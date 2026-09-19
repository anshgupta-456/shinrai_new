"""XLSX → ParsedDocument via openpyxl (native; no LibreOffice funnel).

Each worksheet becomes one page (a ``kind="page"`` segment, 0-based index →
1-based page in the chunker), prefixed with the sheet title so retrieval can
find "which sheet". Cells are read with ``data_only=True`` (cached computed
values) and rendered as tab-separated rows. The typed ``tables[]`` grid keeps
real cells (W2.3) — ``markdown`` stays empty so ``append_table_sections`` does
not duplicate the sheet body.

Fail-closed on an unreadable workbook; bbox null (no rendered page).
"""
from __future__ import annotations

import io
from datetime import date, datetime, time

from openpyxl import load_workbook

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.types import ParsedDocument, Section, StructuredTable, TextSegment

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


def _merged_fill(ws) -> dict[tuple[int, int], object]:
    """Map every cell in a merged range to the top-left value."""
    out: dict[tuple[int, int], object] = {}
    ranges = getattr(getattr(ws, "merged_cells", None), "ranges", None) or []
    for mr in ranges:
        val = ws.cell(mr.min_row, mr.min_col).value
        for r in range(mr.min_row, mr.max_row + 1):
            for c in range(mr.min_col, mr.max_col + 1):
                out[(r, c)] = val
    return out


def _sheet_grid(ws) -> list[list[str]]:
    fill = _merged_fill(ws)
    rows: list[list[str]] = []
    for r_i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        cells: list[str] = []
        for c_i, v in enumerate(row, start=1):
            cells.append(_fmt(fill.get((r_i, c_i), v)))
        while cells and cells[-1] == "":
            cells.pop()
        if any(cells):
            rows.append(cells)
    return rows


def _typed_table(index: int, page: int, grid: list[list[str]]) -> StructuredTable:
    headers = [list(grid[0])] if grid else []
    labels = [str(c) for c in (headers[0] if headers else [])]
    return StructuredTable(
        table_index=index,
        page_number=page,
        rows=[list(r) for r in grid],
        row_count=len(grid),
        column_count=max((len(r) for r in grid), default=0),
        header_rows=headers,
        col_labels=labels,
        markdown="",
        raw_text="",
    )


class XlsxParser:
    """interfaces.TextParser for ``.xlsx`` (openpyxl, MIT)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        try:
            wb = load_workbook(io.BytesIO(data), data_only=True)
        except Exception:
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
        tables: list[StructuredTable] = []
        try:
            for ws in wb.worksheets:
                grid = _sheet_grid(ws)
                if not grid:
                    continue
                title = scrub_nul(str(ws.title or "")).strip()
                body = "\n".join("\t".join(r) for r in grid)
                sheet_texts.append(f"# {title}\n{body}" if title else body)
                sheet_names.append(title)
                tables.append(_typed_table(len(tables), len(sheet_texts), grid))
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
            tables=tables,
            parser_meta={"parser": "openpyxl", "sheets": sheet_names},
        )
