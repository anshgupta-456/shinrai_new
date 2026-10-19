"""PowerPoint: everything on a slide is read — grouped shapes, charts, SmartArt, pictures, and the speaker notes.

Measured 2026-10-11 on a real store: 189 of the 1,503 words in a 31-slide deck (all of them speaker notes) never reached the index, and
the parser walked only top-level text frames and tables, so text inside a GROUP of shapes, a chart's title and labels, SmartArt, and
text printed in a PICTURE on a slide were all invisible to it. A deck is the document type where all of those are normal.
"""
from __future__ import annotations

import io
import types

import PIL.Image
import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from shinrai_ingest.adapters import image_text
from shinrai_ingest.parsers.pptx import PptxParser


def _png(w=400, h=200, color=(20, 120, 220)) -> bytes:
    buf = io.BytesIO()
    PIL.Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _deck(build) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)
    build(prs)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _textbox(slide, text, left=1, top=1):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(4), Inches(1))
    tb.text_frame.text = text
    return tb


class Reader:
    """A stand-in for OfficeImageReader: answers per picture by its size, counts calls."""

    def __init__(self, answers: dict[tuple[int, int], str] | None = None, unreachable: bool = False):
        self.answers = answers or {}
        self.calls: list[tuple[int, int]] = []
        self.report = image_text.PassReport()
        if unreachable:
            self.report.unreachable = True

    def __call__(self, blob: bytes) -> str:
        im = PIL.Image.open(io.BytesIO(blob))
        self.calls.append(im.size)
        self.report.read += 1
        return self.answers.get(im.size, "")


def _parse(data, reader=None):
    return PptxParser(image_reader_factory=(lambda: reader) if reader else None).parse(data, "deck.pptx")


# ── text on the slide ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_text_frames_and_tables_are_read_as_before():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "Q4 Rollout Plan"
        _textbox(s, "Pilot starts 3 February in the Osaka plant.")
        t = s.shapes.add_table(2, 2, Inches(1), Inches(3), Inches(4), Inches(1)).table
        t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Item", "Qty", "Seal kit", "12"

    doc = _parse(_deck(build))
    assert "Q4 Rollout Plan" in doc.text and "Pilot starts 3 February in the Osaka plant." in doc.text
    assert "Item | Qty" in doc.text and "Seal kit | 12" in doc.text
    assert doc.page_count == 1 and doc.source_kind == "office" and doc.ocr_used is False


def test_text_inside_a_group_of_shapes_is_read_including_nested_groups():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        outer = s.shapes.add_group_shape()
        a = outer.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
        a.text_frame.text = "GROUP-ONE inside a group"
        inner = outer.shapes.add_group_shape()
        b = inner.shapes.add_textbox(Inches(1), Inches(3), Inches(3), Inches(1))
        b.text_frame.text = "GROUP-TWO inside a group inside a group"

    doc = _parse(_deck(build))
    assert "GROUP-ONE inside a group" in doc.text
    assert "GROUP-TWO inside a group inside a group" in doc.text


def test_a_charts_title_categories_series_and_values_are_read():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        data = CategoryChartData()
        data.categories = ["ECE", "CSE", "EE"]
        data.add_series("Students", (133, 115, 35))
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(4), data)
        gf.chart.has_title = True
        gf.chart.chart_title.text_frame.text = "Cohort by branch"

    doc = _parse(_deck(build))
    for needle in ("Cohort by branch", "ECE", "CSE", "EE", "Students", "133", "115", "35"):
        assert needle in doc.text, needle


def test_speaker_notes_are_read_and_attached_to_their_slide():
    def build(prs):
        a = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(a, "Slide one body")
        a.notes_slide.notes_text_frame.text = "NOTES-ONE: open by thanking the team, then show the pilot map."
        b = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(b, "Slide two body")
        b.notes_slide.notes_text_frame.text = "NOTES-TWO: the vendor call is on Friday."

    doc = _parse(_deck(build))
    pages = [doc.text[s.char_start : s.char_end] for s in doc.segments if s.kind == "page"]
    assert "NOTES-ONE" in pages[0] and "NOTES-TWO" not in pages[0]
    assert "NOTES-TWO" in pages[1]
    assert pages[0].index("Slide one body") < pages[0].index("NOTES-ONE"), "notes come after the slide's own text"


def test_a_slide_without_notes_has_no_notes_text():
    def build(prs):
        _textbox(prs.slides.add_slide(prs.slide_layouts[6]), "Only a body")

    doc = _parse(_deck(build))
    assert "otes" not in doc.text


def test_smartart_text_is_read():
    """SmartArt (a process diagram, an org chart) keeps its words in a diagram data part, not in a text frame."""
    import zipfile

    def build(prs):
        _textbox(prs.slides.add_slide(prs.slide_layouts[6]), "Process")

    base = _deck(build)
    # graft a diagram data part onto slide 1 the way PowerPoint stores one
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            blob = zin.read(item.filename)
            if item.filename == "ppt/slides/_rels/slide1.xml.rels":
                blob = blob.replace(
                    b"</Relationships>",
                    b'<Relationship Id="rIdD1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData" Target="../diagrams/data1.xml"/></Relationships>',
                )
            if item.filename == "[Content_Types].xml":
                blob = blob.replace(
                    b"</Types>",
                    b'<Override PartName="/ppt/diagrams/data1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml"/></Types>',
                )
            zout.writestr(item, blob)
        zout.writestr(
            "ppt/diagrams/data1.xml",
            '<?xml version="1.0"?><dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst><dgm:pt><dgm:t><a:bodyPr/><a:p><a:r><a:t>Plan</a:t></a:r></a:p></dgm:t></dgm:pt>'
            "<dgm:pt><dgm:t><a:bodyPr/><a:p><a:r><a:t>SMARTART-BUILD</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>",
        )
    doc = _parse(out.getvalue())
    assert "SMARTART-BUILD" in doc.text


# ── pictures ────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_text_printed_in_a_picture_on_a_slide_is_read_in_place():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(s, "Architecture overview")
        s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))
        _textbox(s, "Closing line", top=6)

    reader = Reader({(400, 200): "Gateway -> Router\nRouter -> Vault"})
    doc = _parse(_deck(build), reader)
    assert "Gateway -> Router\nRouter -> Vault" in doc.text
    assert doc.text.index("Architecture overview") < doc.text.index("Gateway -> Router") < doc.text.index("Closing line")
    assert doc.ocr_used is True
    assert doc.parser_meta["pictures_read"] == 1


def test_a_picture_inside_a_group_is_read_too():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        g = s.shapes.add_group_shape()
        g.shapes.add_picture(io.BytesIO(_png(300, 150)), Inches(1), Inches(1))

    reader = Reader({(300, 150): "FIGURE-IN-GROUP caption text"})
    assert "FIGURE-IN-GROUP caption text" in _parse(_deck(build), reader).text


def test_what_the_slide_already_says_is_not_repeated_from_its_picture():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(s, "Total candidates 283")
        s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))

    reader = Reader({(400, 200): "Total candidates 283\nCSE 115"})
    doc = _parse(_deck(build), reader)
    assert doc.text.count("Total candidates 283") == 1 and "CSE 115" in doc.text


def test_a_picture_that_says_nothing_adds_nothing():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(s, "Body")
        s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))

    doc = _parse(_deck(build), Reader({}))
    assert doc.text.strip() == "Body" and doc.ocr_used is False


def test_without_a_reader_pictures_are_ignored_and_nothing_breaks():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(s, "Body")
        s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))

    doc = _parse(_deck(build), None)
    assert doc.text.strip() == "Body"


def test_an_ocr_server_that_went_away_flags_the_document_for_a_later_read():
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        _textbox(s, "Body")
        s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))

    doc = _parse(_deck(build), Reader({}, unreachable=True))
    assert doc.parser_meta["ocr_unavailable"] is True


def test_the_same_picture_used_twice_is_read_once_per_use_but_never_crashes():
    def build(prs):
        for _ in range(2):
            s = prs.slides.add_slide(prs.slide_layouts[6])
            s.shapes.add_picture(io.BytesIO(_png(400, 200)), Inches(1), Inches(2))

    reader = Reader({(400, 200): "Shared logo text"})
    doc = _parse(_deck(build), reader)
    assert doc.text.count("Shared logo text") == 2
    assert len(reader.calls) == 1, "the same image bytes are not sent to OCR twice"


def test_segments_add_up_and_every_slide_is_a_page():
    def build(prs):
        for k in range(3):
            s = prs.slides.add_slide(prs.slide_layouts[6])
            _textbox(s, f"Slide {k}")
            s.notes_slide.notes_text_frame.text = f"note {k}"

    doc = _parse(_deck(build))
    pages = [s for s in doc.segments if s.kind == "page"]
    assert len(pages) == 3 == doc.page_count
    assert "\n\n".join(doc.text[s.char_start : s.char_end] for s in pages) == doc.text


def test_chart_values_keep_their_digits():
    """`{v:g}` kept six significant digits: a revenue chart's 1,234,567 read '1.23457e+06'."""
    def build(prs):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        data = CategoryChartData()
        data.categories = ["FY25", "FY26"]
        data.add_series("Revenue", (1275000.0, 1234567.89))
        s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(4), data)

    doc = _parse(_deck(build))
    assert "FY25: 1275000" in doc.text and "FY26: 1234567.89" in doc.text, doc.text
    assert "e+06" not in doc.text
