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
