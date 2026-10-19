"""Legacy XLS (BIFF) → ParsedDocument via xlrd (BSD-3, pure Python; no LibreOffice funnel).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Same document shape as the .xlsx parser (`parsers/xlsx.py`): every non-empty worksheet is one page headed `# <sheet name>`, rows are
tab-separated, merged ranges are filled from their top-left cell, dates/booleans/numbers are formatted the same way, and a typed
``tables[]`` grid keeps the real cells. `assemble_workbook` is shared, so offsets and sections are identical.

Not every file named ``.xls`` is a BIFF workbook: exports often save an .xlsx under the old name, and some tools write an HTML table.
An .xlsx in disguise is read as one. Anything else that is not a workbook is a 422 — fail closed, never a crash and never a guess.
"""
from __future__ import annotations

import io
import zipfile

try:
    import xlrd
except ModuleNotFoundError:  # a host without the optional package (the model box): .xls is declined with a clear 415, nothing else is affected
    xlrd = None  # type: ignore[assignment]

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.parsers.xlsx import SHEET_JOIN, XlsxParser, _typed_table, assemble_workbook, format_number  # noqa: F401
from shinrai_ingest.types import ParsedDocument, StructuredTable

_MAX_CELLS = 2_000_000  # a worksheet this large is not a document; stop before it eats the sidecar's memory


def _fmt(cell: xlrd.sheet.Cell, datemode: int) -> str:
    kind, value = cell.ctype, cell.value
    if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if kind == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if value else "FALSE"
    if kind == xlrd.XL_CELL_ERROR:
        return ""  # #N/A, #DIV/0!: not content
    if kind == xlrd.XL_CELL_DATE:
        try:
            dt = xlrd.xldate_as_datetime(value, datemode)
        except Exception:  # noqa: BLE001
            return format_number(value)
        return dt.strftime("%Y-%m-%d") if (dt.hour, dt.minute, dt.second) == (0, 0, 0) else dt.strftime("%Y-%m-%d %H:%M:%S")
    if kind == xlrd.XL_CELL_NUMBER:
        return format_number(value)
    return scrub_nul(str(value)).replace("\n", " ").replace("\t", " ")


def _merged_fill(sheet) -> dict[tuple[int, int], tuple[int, int]]:
    """Map every cell inside a merged range to its top-left cell (0-based)."""
    out: dict[tuple[int, int], tuple[int, int]] = {}
    for rlo, rhi, clo, chi in getattr(sheet, "merged_cells", None) or []:
        for r in range(rlo, rhi):
            for c in range(clo, chi):
                out[(r, c)] = (rlo, clo)
    return out


def _grid(sheet, datemode: int) -> list[list[str]]:
    if sheet.nrows * max(sheet.ncols, 1) > _MAX_CELLS:
        raise GuardRejection(422, "the .xls worksheet is too large to read", "xls ワークシートが大きすぎて読み込めません")
    fill = _merged_fill(sheet)
    rows: list[list[str]] = []
    for r in range(sheet.nrows):
        cells: list[str] = []
        for c in range(sheet.ncols):
            src = fill.get((r, c), (r, c))
            cells.append(_fmt(sheet.cell(*src), datemode))
        while cells and cells[-1] == "":
            cells.pop()
        if any(cells):
            rows.append(cells)
    return rows


def _unreadable() -> GuardRejection:
    return GuardRejection(422, "could not read the .xls file", "xls ファイルを読み込めませんでした")


class XlsParser:
    """interfaces.TextParser for ``.xls`` (xlrd)."""

    def __init__(self, xlsx_parser: XlsxParser | None = None) -> None:
        self._xlsx = xlsx_parser or XlsxParser()

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        if data[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(data)):
            # an .xlsx saved under the old name: read it as what it is
            return self._xlsx.parse(data, filename)
        if xlrd is None:
            raise GuardRejection(
                415,
                "legacy .xls files need the 'xlrd' package, which is not installed on this server — save the file as .xlsx and upload it again",
                "旧形式の .xls の読み取りには 'xlrd' パッケージが必要ですが、このサーバーにはインストールされていません。.xlsx として保存して、もう一度アップロードしてください",
            )
        try:
            try:
                wb = xlrd.open_workbook(file_contents=data, formatting_info=True)  # merged ranges need the formatting records
            except NotImplementedError:
                wb = xlrd.open_workbook(file_contents=data)
        except GuardRejection:
            raise
        except Exception as exc:  # noqa: BLE001  (XLRDError, struct.error, IndexError on truncated BIFF, …)
            raise _unreadable() from exc

        sheet_texts: list[str] = []
        sheet_names: list[str] = []
        tables: list[StructuredTable] = []
        try:
            for sheet in wb.sheets():
                grid = _grid(sheet, wb.datemode)
                if not grid:
                    continue
                title = scrub_nul(str(sheet.name or "")).strip()
                body = "\n".join("\t".join(r) for r in grid)
                sheet_texts.append(f"# {title}\n{body}" if title else body)
                sheet_names.append(title)
                tables.append(_typed_table(len(tables), len(sheet_texts), grid))
        except GuardRejection:
            raise
        except Exception as exc:  # noqa: BLE001
            raise _unreadable() from exc
        finally:
            wb.release_resources()

        text, segments, sections = assemble_workbook(sheet_texts, sheet_names, tables)
        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="office",
            page_count=len(sheet_texts) if sheet_texts else None,
            ocr_used=False,
            sections=sections,
            tables=tables,
            parser_meta={"parser": "xlrd", "sheets": sheet_names},
        )
