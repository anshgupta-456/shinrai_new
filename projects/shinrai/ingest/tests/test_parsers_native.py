"""Native format parser unit tests (document-first RAG, Stage 1).

Each parser builds its own in-memory fixture (python-docx / openpyxl / bytes)
so the suite is hermetic and runs on the Mac gate with no engines. Assertions
cover: correct source_kind (contract values), Japanese text survival, table /
sheet / row structure, page-segment page numbering (0-based index → 1-based
page — the bug the discarded attempt shipped), and fail-closed on bad input.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from shinrai_ingest.chunker import chunk_parsed
from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.parsers.csv import CsvParser
from shinrai_ingest.parsers.docx import DocxParser
from shinrai_ingest.parsers.markdown import MarkdownParser
from shinrai_ingest.parsers.xlsx import XlsxParser

CONTRACT = json.loads((Path(__file__).resolve().parent / "contract_v1.json").read_text())


# ── fixtures (built in-memory) ───────────────────────────────────────────────
def _make_docx() -> bytes:
    from docx import Document

    d = Document()
    d.add_heading("契約書", level=1)
    d.add_paragraph("本文の段落です。")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "項目"
    t.cell(0, 1).text = "金額"
    t.cell(1, 0).text = "売上"
    t.cell(1, 1).text = "1000"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "売上"
    ws.append(["月", "金額"])
    ws.append(["1月", 100])
    ws2 = wb.create_sheet("経費")
    ws2.append(["項目", "額"])
    ws2.append(["家賃", 50])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── DOCX ─────────────────────────────────────────────────────────────────────
def test_docx_extracts_paragraphs_and_tables_in_order():
    doc = DocxParser().parse(_make_docx(), "c.docx")
    assert doc.source_kind == "office"
    assert doc.source_kind in CONTRACT["source_kinds"]
    assert "契約書" in doc.text
    assert "本文の段落です。" in doc.text
    # table renders as tab-separated rows
    assert "項目\t金額" in doc.text
    assert "売上\t1000" in doc.text
    # reading order: heading before body before table
    assert doc.text.index("契約書") < doc.text.index("本文の段落です。") < doc.text.index("項目\t金額")
    # one logical page → chunks resolve to page 1
    assert doc.page_count == 1
    chunks = chunk_parsed(doc)
    assert chunks and all(c.page_start == 1 and c.page_end == 1 for c in chunks)
    assert len(doc.tables) == 1
    assert doc.tables[0].rows == [["項目", "金額"], ["売上", "1000"]]
    assert doc.tables[0].col_labels == ["項目", "金額"]
    assert doc.tables[0].markdown == ""


def test_docx_unreadable_is_422():
    with pytest.raises(GuardRejection) as ei:
        DocxParser().parse(b"this is not a docx", "x.docx")
    assert ei.value.status_code == 422


def test_docx_empty_document_is_safe():
    from docx import Document

    buf = io.BytesIO()
    Document().save(buf)
    doc = DocxParser().parse(buf.getvalue(), "empty.docx")
    assert doc.text == ""
    assert chunk_parsed(doc) == []


# ── XLSX ─────────────────────────────────────────────────────────────────────
def test_xlsx_each_sheet_is_a_page_with_correct_numbering():
    doc = XlsxParser().parse(_make_xlsx(), "b.xlsx")
    assert doc.source_kind == "office"
    assert "売上" in doc.text and "経費" in doc.text
    assert "月\t金額" in doc.text
    assert "1月\t100" in doc.text
    assert "家賃\t50" in doc.text
    assert doc.page_count == 2
    # 0-based page-segment index → 1-based page (the discarded attempt set this
    # to a running counter, so sheet 0 wrongly became page 2). Prove page 1/2.
    page_segments = [s for s in doc.segments if s.kind == "page"]
    assert [s.index for s in page_segments] == [0, 1]
    # Small sheets may merge into one chunk spanning pages 1–2; what matters is
    # the pages COVERED are exactly {1, 2} — never a phantom page 3/4 (the
    # discarded attempt's running-counter bug would have produced those).
    chunks = chunk_parsed(doc)
    covered: set[int] = set()
    for c in chunks:
        covered.update(range(c.page_start, c.page_end + 1))
    assert covered == {1, 2}
    assert len(doc.tables) == 2
    assert doc.tables[0].rows[0] == ["月", "金額"]
    assert doc.tables[0].rows[1] == ["1月", "100"]
    assert doc.tables[0].col_labels == ["月", "金額"]
    assert doc.tables[0].markdown == ""
    assert doc.tables[1].page_number == 2
    assert doc.tables[1].rows[1] == ["家賃", "50"]


def test_xlsx_number_and_none_formatting():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["a", None, 3.5])
    ws.append([None, None, None])  # fully empty row dropped
    buf = io.BytesIO()
    wb.save(buf)
    doc = XlsxParser().parse(buf.getvalue(), "n.xlsx")
    assert "3.5" in doc.text
    # interior blank preserved for alignment: a \t <empty> \t 3.5
    assert "a\t\t3.5" in doc.text
    # only one data row survived
    assert doc.text.count("\n") <= 1  # sheet title line + one data row


def test_xlsx_merged_cells_fill_the_typed_grid():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "CF"
    ws.append(["Activity", "USD mm"])
    ws["A2"] = "Cash from Operations"
    ws["B2"] = 340.1
    ws["B3"] = 12.0
    ws.merge_cells("A2:A3")
    buf = io.BytesIO()
    wb.save(buf)
    doc = XlsxParser().parse(buf.getvalue(), "cf.xlsx")
    assert doc.tables[0].rows[1][0] == "Cash from Operations"
    assert doc.tables[0].rows[2][0] == "Cash from Operations"
    assert doc.tables[0].rows[1][1] == "340.1"
    assert "Cash from Operations\t340.1" in doc.text
    assert "Cash from Operations\t12" in doc.text


def test_xlsx_unreadable_is_422():
    with pytest.raises(GuardRejection) as ei:
        XlsxParser().parse(b"not a workbook", "x.xlsx")
    assert ei.value.status_code == 422


# ── CSV ──────────────────────────────────────────────────────────────────────
def test_csv_utf8_tab_separated_single_page():
    doc = CsvParser().parse("月,金額\n1月,100\n".encode("utf-8"), "d.csv")
    assert doc.source_kind == "text"
    assert doc.text == "月\t金額\n1月\t100"
    assert doc.page_count == 1
    chunks = chunk_parsed(doc)
    assert chunks and all(c.page_start == 1 for c in chunks)


def test_csv_shift_jis_japanese_decodes():
    doc = CsvParser().parse("氏名,部署\n田中,営業".encode("shift_jis"), "sjis.csv")
    assert "氏名\t部署" in doc.text
    assert "田中\t営業" in doc.text


def test_csv_interior_empty_cell_preserved():
    doc = CsvParser().parse(b"a,,c\n", "e.csv")
    assert doc.text == "a\t\tc"


# ── Markdown (Stage 1: byte-identical to the plain-text lane) ────────────────
def test_markdown_preserves_raw_markdown_and_is_text():
    doc = MarkdownParser().parse("# 議事録\n\n決定事項です。".encode(), "memo.md")
    assert doc.source_kind == "text"
    assert doc.page_count is None
    # raw markdown preserved verbatim (heading marker kept) — the e2e contract
    assert doc.text.startswith("# 議事録")
    seg = doc.segments[0]
    assert seg.kind == "text" and seg.char_start == 0 and seg.char_end == len(doc.text)


def test_markdown_matches_plain_text_lane_byte_for_byte():
    """Stage 1 must not change .md behavior: identical to LiteParse's own
    plain-text handler for the same bytes."""
    from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

    raw = "# タイトル\n\n段落1。\n\n段落2。".encode()
    md = MarkdownParser().parse(raw, "a.md")
    plain = LiteParseTextParser()._parse_plain_text(raw)
    assert md.text == plain.text
    assert md.source_kind == plain.source_kind == "text"
    assert md.page_count == plain.page_count
    assert [(s.kind, s.char_start, s.char_end) for s in md.segments] == [
        (s.kind, s.char_start, s.char_end) for s in plain.segments
    ]
