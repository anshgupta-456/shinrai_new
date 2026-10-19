"""Excel: pictures, chart titles and cell comments are read, not just cell values.

A workbook that a person hands around carries more than its grid: a screenshot of the source system pasted beside the numbers, a
chart whose title says what the numbers are, a comment on the cell that explains the odd one. The native parser read cells only.
"""
from __future__ import annotations

import io

import PIL.Image
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image as XlImage
from shinrai_ingest.adapters import image_text
from shinrai_ingest.parsers.xlsx import XlsxParser


def _png(w=400, h=200) -> bytes:
    buf = io.BytesIO()
    PIL.Image.new("RGB", (w, h), (20, 120, 220)).save(buf, format="PNG")
    return buf.getvalue()


def _book(build) -> bytes:
    wb = Workbook()
    build(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Reader:
    def __init__(self, answers=None, unreachable=False):
        self.answers = answers or {}
        self.calls = []
        self.report = image_text.PassReport()
        self.report.unreachable = unreachable

    def __call__(self, blob: bytes) -> str:
        size = PIL.Image.open(io.BytesIO(blob)).size
        self.calls.append(size)
        self.report.read += 1
        return self.answers.get(size, "")


def _parse(data, reader=None):
    return XlsxParser(image_reader_factory=(lambda: reader) if reader else None).parse(data, "sheet.xlsx")


def test_cells_are_read_as_before():
    def build(wb):
        ws = wb.active
        ws.title = "Prices"
        ws.append(["Item", "Unit price"])
        ws.append(["Quasar-9 pump", 4250])

    out = _parse(_book(build))
    assert "# Prices" in out.text and "Quasar-9 pump\t4250" in out.text
    assert out.source_kind == "office" and out.ocr_used is False


def test_a_cell_comment_is_read_with_its_cell_reference():
    def build(wb):
        ws = wb.active
        ws["A1"] = "Unit price"
        ws["B2"] = 4250
        ws["B2"].comment = Comment("COMMENT-NOTE: price valid until 30 November.", "Sato")

    out = _parse(_book(build))
    assert "COMMENT-NOTE: price valid until 30 November." in out.text
    assert "B2" in out.text, "the cell the comment is on is named"


def test_a_charts_title_is_read():
    def build(wb):
        ws = wb.active
        for row in (["Branch", "Students"], ["ECE", 133], ["CSE", 115], ["EE", 35]):
            ws.append(row)
        chart = BarChart()
        chart.title = "Cohort by branch"
        chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
        chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=4))
        ws.add_chart(chart, "E2")

    out = _parse(_book(build))
    assert "Cohort by branch" in out.text
    assert "ECE\t133" in out.text


def test_text_printed_in_a_picture_on_a_sheet_is_read_into_that_sheet():
    def build(wb):
        ws = wb.active
        ws.title = "Orders"
        ws["A1"] = "Order"
        ws["B1"] = 4471
        ws.add_image(XlImage(io.BytesIO(_png(400, 200))), "D2")
        wb.create_sheet("Other")["A1"] = "Second sheet"

    reader = Reader({(400, 200): "ERP screenshot: PO 4471 approved"})
    out = _parse(_book(build), reader)
    sheets = [out.text[s.char_start : s.char_end] for s in out.segments if s.kind == "page"]
    assert "ERP screenshot: PO 4471 approved" in sheets[0]
    assert "ERP screenshot" not in sheets[1]
    assert out.ocr_used is True and out.parser_meta["pictures_read"] == 1


def test_a_picture_that_says_nothing_adds_nothing():
    def build(wb):
        wb.active["A1"] = "Only a cell"
        wb.active.add_image(XlImage(io.BytesIO(_png(400, 200))), "D2")

    out = _parse(_book(build), Reader({}))
    assert out.text.strip() == "# Sheet\nOnly a cell" and out.ocr_used is False


def test_without_a_reader_pictures_are_ignored():
    def build(wb):
        wb.active["A1"] = "Cell"
        wb.active.add_image(XlImage(io.BytesIO(_png(400, 200))), "D2")

    assert "Cell" in _parse(_book(build), None).text


def test_an_ocr_server_that_went_away_flags_the_workbook():
    def build(wb):
        wb.active["A1"] = "Cell"
        wb.active.add_image(XlImage(io.BytesIO(_png(400, 200))), "D2")

    assert _parse(_book(build), Reader({}, unreachable=True)).parser_meta["ocr_unavailable"] is True


def test_a_sheet_with_only_a_picture_is_still_a_sheet():
    """Nothing in the grid, a screenshot on it: the screenshot's text is the sheet."""

    def build(wb):
        wb.active.title = "Screenshot"
        wb.active.add_image(XlImage(io.BytesIO(_png(400, 200))), "A1")

    out = _parse(_book(build), Reader({(400, 200): "Invoice INV-2026-1043 due 30 November"}))
    assert "Invoice INV-2026-1043 due 30 November" in out.text
    assert out.page_count == 1


def test_the_typed_tables_keep_only_the_cells():
    """The structured grid is for table reasoning; comments and picture text must not leak into it."""

    def build(wb):
        ws = wb.active
        ws.append(["a", "b"])
        ws["A1"].comment = Comment("not a cell", "x")

    out = _parse(_book(build))
    assert out.tables[0].rows == [["a", "b"]]


def test_a_picture_only_sheet_adds_no_empty_table_to_the_typed_grid():
    def build(wb):
        wb.active["A1"] = "a"
        shot = wb.create_sheet("Screenshot")
        shot.add_image(XlImage(io.BytesIO(_png(400, 200))), "A1")

    out = _parse(_book(build), Reader({(400, 200): "ERP screen: PO 4471 approved"}))
    assert [t.rows for t in out.tables] == [[["a"]]], "only the sheet with cells has a typed grid"
    assert out.page_count == 2


def test_large_and_precise_numbers_are_not_rounded_to_six_digits():
    """`f"{v:g}"` keeps six significant digits: 1234567.89 became '1.23457e+06' and 1275000.0 became '1.275e+06' — money lost in the index."""
    import io

    from openpyxl import Workbook
    from shinrai_ingest.parsers.xlsx import XlsxParser

    wb = Workbook()
    ws = wb.active
    ws.title = "Money"
    ws.append(["total", 1275000.0, 1234567.89, 0.1 + 0.2, 980.5, 12, 0.000123, 98765432109.0])
    buf = io.BytesIO()
    wb.save(buf)
    text = XlsxParser().parse(buf.getvalue(), "m.xlsx").text
    assert text.endswith("total\t1275000\t1234567.89\t0.3\t980.5\t12\t0.000123\t98765432109"), text


def _workbook_with_formulas(cache_total: bool) -> bytes:
    """A sheet whose totals are formulas. openpyxl (like pandas, many exporters) writes NO cached results; Excel does."""
    import io
    import zipfile

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "見積"
    ws.append(["数量", "単価", "合計"])
    ws.append([300, 4250, "=A2*B2"])
    ws.append([12, 980, "=A3*B3"])
    ws.append([None, None, "=SUM(C2:C3)"])
    buf = io.BytesIO()
    wb.save(buf)
    if not cache_total:
        return buf.getvalue()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            blob = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                xml = blob.decode("utf-8")
                xml = xml.replace("<f>A2*B2</f><v></v>", "<f>A2*B2</f><v>1275000</v>")
                assert "<v>1275000</v>" in xml, "the cached result was injected"
                blob = xml.encode("utf-8")
            zout.writestr(item, blob)
    return out.getvalue()


def test_a_formula_with_no_cached_result_shows_its_formula_instead_of_vanishing():
    """Found 2026-10-15: the 合計 (total) column was dropped from the index — every uncached formula read as an empty cell."""
    from shinrai_ingest.parsers.xlsx import XlsxParser

    text = XlsxParser().parse(_workbook_with_formulas(cache_total=False), "est.xlsx").text
    assert "300\t4250\t=A2*B2" in text
    assert "12\t980\t=A3*B3" in text
    assert "=SUM(C2:C3)" in text, "a formula-only row is not dropped"


def test_a_cached_result_wins_over_the_formula_text():
    from shinrai_ingest.parsers.xlsx import XlsxParser

    text = XlsxParser().parse(_workbook_with_formulas(cache_total=True), "est.xlsx").text
    assert "300\t4250\t1275000" in text, text
    assert "=A2*B2" not in text, "the computed value is what the sheet shows"
    assert "12\t980\t=A3*B3" in text, "only the cells without a cached value fall back to the formula"
