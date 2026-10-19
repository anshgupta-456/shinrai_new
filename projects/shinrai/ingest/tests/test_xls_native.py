"""Legacy .xls is read natively (xlrd), not through LibreOffice.

Measured 2026-10-15: the BE accepts `.xls`, the Windows laptop plane has no LibreOffice, and every .xls came back as an
opaque 500 (now a clear 415). Legacy workbooks are common in Japanese offices, and unlike .doc/.ppt a BIFF workbook can be
read in pure Python. The document has the same shape as the .xlsx one: a page per non-empty sheet, `# <sheet>` heading,
tab-separated rows, a typed table per sheet.
"""
from __future__ import annotations

import io
from pathlib import Path

import pytest
from openpyxl import Workbook
from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.parser_router import ParserRouter
from shinrai_ingest.parsers.xls import XlsParser

FIXTURE = Path(__file__).parent / "fixtures" / "sample_legacy.xls"


@pytest.fixture(scope="module")
def doc():
    return XlsParser().parse(FIXTURE.read_bytes(), "prices.xls")


def test_every_non_empty_sheet_is_a_page_with_its_name_and_its_cells(doc):
    assert doc.source_kind == "office"
    assert doc.page_count == 2, "the empty sheet is not a page"
    assert doc.text.startswith("# Prices\nItem\tUnit price (JPY)\tNote\n")
    assert "Quasar-9 pump\t4250\tXLS-MARKER list price" in doc.text, "whole numbers stay whole"
    assert "Seal kit\t980.5\t在庫あり" in doc.text, "decimals and Japanese survive"
    assert "# 議事録\n決定事項\n発注書4471を承認\t1275000" in doc.text
    assert [s.kind for s in doc.segments] == ["page", "page"]
    assert doc.parser_meta["sheets"] == ["Prices", "議事録"]


def test_dates_and_booleans_are_formatted_like_the_xlsx_parser(doc):
    assert "Ship date\t2026-10-04\tTRUE" in doc.text


def test_a_merged_range_is_read_once_not_dropped(doc):
    assert "Merged footer across three columns" in doc.text


def test_page_offsets_are_exact_and_each_sheet_has_a_section_and_a_table(doc):
    for seg in doc.segments:
        assert doc.text[seg.char_start:seg.char_end].startswith("# ")
    assert [s.heading for s in doc.sections] == ["Prices", "議事録"]
    assert len(doc.tables) == 2 and doc.tables[0].col_labels[:2] == ["Item", "Unit price (JPY)"]


def test_the_router_sends_xls_to_the_native_parser_not_liteparse():
    class Boom:
        def parse(self, *_):  # noqa: ANN002
            raise AssertionError("must not reach LiteParse/LibreOffice for .xls")

    out = ParserRouter(fallback=Boom()).parse(FIXTURE.read_bytes(), "Prices.XLS")
    assert "XLS-MARKER" in out.text


def test_an_xlsx_saved_with_an_xls_name_is_still_read():
    wb = Workbook()
    wb.active.title = "Sheet1"
    wb.active.append(["part", "qty"])
    wb.active.append(["bolt", 12])
    buf = io.BytesIO()
    wb.save(buf)
    out = XlsParser().parse(buf.getvalue(), "export.xls")
    assert "# Sheet1\npart\tqty\nbolt\t12" in out.text


@pytest.mark.parametrize("junk", [b"", b"not an excel file at all", b"<html><table><tr><td>x</td></tr></table></html>", b"\xd0\xcf\x11\xe0 truncated"])
def test_a_file_that_is_not_a_workbook_is_a_422_not_a_crash(junk):
    with pytest.raises(GuardRejection) as e:
        XlsParser().parse(junk, "broken.xls")
    assert e.value.status_code == 422
    assert ".xls" in e.value.detail_en


def test_without_xlrd_an_xls_is_declined_with_a_415_and_the_module_still_imports(monkeypatch) -> None:
    import pytest

    from shinrai_ingest.guards import GuardRejection
    from shinrai_ingest.parsers import xls

    monkeypatch.setattr(xls, "xlrd", None)
    with pytest.raises(GuardRejection) as err:
        xls.XlsParser().parse(b"\xd0\xcf\x11\xe0 not a zip", "old.xls")
    assert err.value.status_code == 415 and "xlsx" in err.value.detail_en
