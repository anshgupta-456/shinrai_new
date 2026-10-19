"""XLSX → ParsedDocument via openpyxl (native; no LibreOffice funnel).

Each worksheet becomes one page (a ``kind="page"`` segment, 0-based index →
1-based page in the chunker), prefixed with the sheet title so retrieval can
find "which sheet". Cells are read with ``data_only=True`` (cached computed
values) and rendered as tab-separated rows. The typed ``tables[]`` grid keeps
real cells (W2.3) — ``markdown`` stays empty so ``append_table_sections`` does
not duplicate the sheet body.

Beyond the cells, each sheet also carries what a person who hands a workbook around puts on it: the text of its CELL COMMENTS
(with the cell they are on), its CHARTS' titles, and the text printed in PICTURES pasted onto it (through the shared OCR image
reader). All of it is appended to the sheet's own text; the typed ``tables[]`` grid stays cells only.

Fail-closed on an unreadable workbook; bbox null (no rendered page).
"""
from __future__ import annotations

import hashlib
import io
import re
from datetime import date, datetime, time
from typing import Callable

from openpyxl import load_workbook

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.types import ParsedDocument, Section, StructuredTable, TextSegment

SHEET_JOIN = "\n\n"


def format_number(value: float) -> str:
    """A spreadsheet number as text. 15 significant digits: enough to drop float noise (0.1+0.2 → 0.3) and never enough to lose
    real digits. The old `:g` kept SIX, so 1275000 read '1.275e+06' and 1234567.89 read '1.23457e+06' — money rounded in the index."""
    if value != value or value in (float("inf"), float("-inf")):
        return ""
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.15g}"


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
        return format_number(value)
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


# Formula text is only worth a second pass over a workbook of ordinary size.
FORMULA_FALLBACK_MAX_BYTES = 25 * 1024 * 1024


def _formula_text(value: object) -> str:
    """`=A2*B2` for a formula cell value from a workbook loaded with data_only=False, else ''."""
    text = getattr(value, "text", value)  # ArrayFormula / DataTableFormula carry the formula in .text
    return scrub_nul(text).replace(chr(10), " ").replace(chr(9), " ") if isinstance(text, str) and text.startswith("=") else ""


def _sheet_grid(ws, ws_formulas=None) -> list[list[str]]:
    """The sheet's cells as text. A formula whose result was never cached (a workbook written by openpyxl, pandas or most exporters
    has no cached results; Excel's own saves do) reads as an empty cell in the values view — the 合計 column of an estimate vanished from
    the index. Those cells show the formula instead; a cached result always wins."""
    fill = _merged_fill(ws)
    rows: list[list[str]] = []
    formula_rows = iter(ws_formulas.iter_rows(values_only=True)) if ws_formulas is not None else iter(())
    for r_i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        frow = next(formula_rows, ())
        cells: list[str] = []
        for c_i, v in enumerate(row, start=1):
            if v is None and (r_i, c_i) not in fill and c_i <= len(frow):
                cells.append(_formula_text(frow[c_i - 1]))
                continue
            cells.append(_fmt(fill.get((r_i, c_i), v)))
        while cells and cells[-1] == "":
            cells.pop()
        if any(cells):
            rows.append(cells)
    return rows


def _squash(text: str) -> str:
    return re.sub(r"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]", "", text.lower())


def _comment_lines(ws) -> list[str]:
    """`B2: <comment text>` for every commented cell of the sheet, in sheet order."""
    out: list[tuple[int, int, str]] = []
    try:
        cells = ws._cells.values()  # only the cells that exist: no walk over a million blanks
    except Exception:  # noqa: BLE001
        cells = [c for row in ws.iter_rows() for c in row]
    for cell in cells:
        try:
            comment = cell.comment
        except Exception:  # noqa: BLE001
            continue
        if comment is not None and (comment.text or "").strip():
            out.append((cell.row, cell.column, f"{cell.coordinate}: " + scrub_nul(comment.text.strip()).replace("\n", " ")))
    return [text for _, _, text in sorted(out)]


def _title_text(title) -> str:
    if title is None:
        return ""
    if isinstance(title, str):
        return title.strip()
    try:
        paras = title.tx.rich.p
        return " ".join("".join((r.t or "") for r in (p.r or [])) for p in paras).strip()
    except Exception:  # noqa: BLE001
        return ""


def _chart_lines(ws) -> list[str]:
    out: list[str] = []
    for chart in getattr(ws, "_charts", []) or []:
        for title in (getattr(chart, "title", None), getattr(getattr(chart, "x_axis", None), "title", None), getattr(getattr(chart, "y_axis", None), "title", None)):
            text = _title_text(title)
            if text and text not in out:
                out.append(scrub_nul(text))
    return out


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


def assemble_workbook(sheet_texts: list[str], sheet_names: list[str], tables: list[StructuredTable]):
    """Per-sheet page segments + flat section tree + joined text → (text, segments, sections).

    Shared by the .xlsx and .xls parsers so both produce exactly the same document shape."""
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
    return text, segments, sections


class XlsxParser:
    """interfaces.TextParser for ``.xlsx`` (openpyxl, MIT).

    `image_reader_factory` makes one reader per workbook (the OCR budgets are per document): a callable `bytes -> str` with a
    `.report` (adapters/image_text.OfficeImageReader). None = pictures are not read.
    """

    def __init__(self, image_reader_factory: Callable[[], object] | None = None) -> None:
        self._factory = image_reader_factory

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

        wb_formulas = None
        if len(data) <= FORMULA_FALLBACK_MAX_BYTES:
            try:
                wb_formulas = load_workbook(io.BytesIO(data), data_only=False)
            except Exception:  # noqa: BLE001  (the values view above already read the file: formulas are a bonus)
                wb_formulas = None
        reader = self._factory() if self._factory else None
        read_cache: dict[str, str] = {}
        any_picture_text = False
        sheet_texts: list[str] = []
        sheet_names: list[str] = []
        tables: list[StructuredTable] = []
        try:
            for ws in wb.worksheets:
                ws_f = wb_formulas[ws.title] if wb_formulas is not None and ws.title in wb_formulas.sheetnames else None
                grid = _sheet_grid(ws, ws_f)
                extras: list[str] = []
                extras.extend(_comment_lines(ws))
                extras.extend(_chart_lines(ws))
                if reader is not None:
                    for image in getattr(ws, "_images", []) or []:
                        try:
                            blob = image._data()
                        except Exception:  # noqa: BLE001
                            continue
                        key = hashlib.sha1(blob).hexdigest()
                        if key not in read_cache:
                            read_cache[key] = reader(blob) or ""
                        seen = _squash("\n".join(["\t".join(r) for r in grid] + extras))
                        fresh = [
                            ln
                            for ln in read_cache[key].split("\n")
                            if ln.strip() and not (len(_squash(ln)) >= 5 and _squash(ln) in seen)
                        ]
                        if fresh:
                            extras.extend(scrub_nul(ln) for ln in fresh)
                            any_picture_text = True
                if not grid and not extras:
                    continue
                title = scrub_nul(str(ws.title or "")).strip()
                body = "\n".join("\t".join(r) for r in grid)
                if extras:
                    body = f"{body}\n\n" + "\n".join(extras) if body else "\n".join(extras)
                sheet_texts.append(f"# {title}\n{body}" if title else body)
                sheet_names.append(title)
                if grid:
                    tables.append(_typed_table(len(tables), len(sheet_texts), grid))
        finally:
            wb.close()
            if wb_formulas is not None:
                wb_formulas.close()

        text, segments, sections = assemble_workbook(sheet_texts, sheet_names, tables)

        meta: dict = {"parser": "openpyxl", "sheets": sheet_names}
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
            page_count=len(sheet_texts) if sheet_texts else None,
            ocr_used=any_picture_text,
            sections=sections,
            tables=tables,
            parser_meta=meta,
        )
