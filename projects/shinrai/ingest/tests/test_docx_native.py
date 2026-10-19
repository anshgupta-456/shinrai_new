"""Word: text boxes, content controls, headers, footers, footnotes and pictures are read, not just body paragraphs and tables.

The native parser walked `iter_inner_content()` — body paragraphs and tables — and nothing else. A cover page built from content
controls, a callout in a text box, a header that names the document, a footnote that carries the citation, a screenshot with text in
it: none of it reached the index. (Measured on a real store the plain-body documents extracted completely; these are the parts a
formatted report, a contract or a paper actually uses.)
"""
from __future__ import annotations

import io
import zipfile

import PIL.Image
from docx import Document
from docx.shared import Inches
from lxml import etree
from shinrai_ingest.adapters import image_text
from shinrai_ingest.parsers.docx import DocxParser

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
V = "urn:schemas-microsoft-com:vml"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"


def _png(w=400, h=200) -> bytes:
    buf = io.BytesIO()
    PIL.Image.new("RGB", (w, h), (20, 120, 220)).save(buf, format="PNG")
    return buf.getvalue()


def _bytes(doc: Document) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _parse(data: bytes, reader=None):
    return DocxParser(image_reader_factory=(lambda: reader) if reader else None).parse(data, "report.docx")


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


# ── body ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_paragraphs_headings_and_tables_are_read_as_before():
    doc = Document()
    doc.add_heading("Service Agreement", level=1)
    doc.add_paragraph("The service level guarantees 99.7 percent uptime.")
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Item", "Fee", "Support", "38"
    out = _parse(_bytes(doc))
    assert "Service Agreement" in out.text and "99.7 percent uptime" in out.text
    assert "Item\tFee" in out.text and "Support\t38" in out.text
    assert [s.heading for s in out.sections] == ["Service Agreement"]
    assert out.ocr_used is False and out.source_kind == "office"


def test_a_content_control_is_read_in_its_place():
    doc = Document()
    doc.add_paragraph("Before")
    body = doc.element.body
    sdt = etree.fromstring(
        f'<w:sdt xmlns:w="{W}"><w:sdtPr/><w:sdtContent><w:p><w:r><w:t>SDT-TITLE Contract between the parties</w:t></w:r></w:p></w:sdtContent></w:sdt>'
    )
    body.insert(len(body) - 1, sdt)  # before sectPr
    doc.add_paragraph("After")
    text = _parse(_bytes(doc)).text
    assert "SDT-TITLE Contract between the parties" in text
    assert text.index("Before") < text.index("SDT-TITLE") < text.index("After")


def test_a_content_control_wrapping_a_table_is_read():
    doc = Document()
    body = doc.element.body
    sdt = etree.fromstring(
        f'<w:sdt xmlns:w="{W}"><w:sdtPr/><w:sdtContent>'
        f"<w:tbl><w:tr><w:tc><w:p><w:r><w:t>SDT-CELL-A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>SDT-CELL-B</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        f"</w:sdtContent></w:sdt>"
    )
    body.insert(len(body) - 1, sdt)
    assert "SDT-CELL-A\tSDT-CELL-B" in _parse(_bytes(doc)).text


def test_a_text_box_is_read_after_the_paragraph_that_holds_it():
    doc = Document()
    p = doc.add_paragraph("Body paragraph")
    run = etree.fromstring(
        f'<w:r xmlns:w="{W}" xmlns:v="{V}"><w:pict><v:shape><v:textbox><w:txbxContent>'
        f"<w:p><w:r><w:t>TEXTBOX-CALLOUT Important: payment is due on the 25th.</w:t></w:r></w:p>"
        f"</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
    )
    p._p.append(run)
    doc.add_paragraph("Next paragraph")
    text = _parse(_bytes(doc)).text
    assert "TEXTBOX-CALLOUT Important: payment is due on the 25th." in text
    assert text.index("Body paragraph") < text.index("TEXTBOX-CALLOUT") < text.index("Next paragraph")


def test_a_modern_text_box_is_read_once_not_twice():
    """Word writes a text box twice: a DrawingML choice and a VML fallback with the same words."""
    doc = Document()
    p = doc.add_paragraph("Body")
    alt = etree.fromstring(
        f'<w:r xmlns:w="{W}" xmlns:mc="{MC}" xmlns:wps="{WPS}" xmlns:v="{V}"><mc:AlternateContent>'
        f"<mc:Choice><wps:wsp><wps:txbx><w:txbxContent><w:p><w:r><w:t>ONCE-ONLY text box words</w:t></w:r></w:p></w:txbxContent></wps:txbx></wps:wsp></mc:Choice>"
        f"<mc:Fallback><w:pict><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>ONCE-ONLY text box words</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>"
        f"</mc:AlternateContent></w:r>"
    )
    p._p.append(alt)
    assert _parse(_bytes(doc)).text.count("ONCE-ONLY text box words") == 1


# ── headers, footers, footnotes ──────────────────────────────────────────────────────────────────────────────────────────


def test_headers_and_footers_are_read_once_even_if_every_section_repeats_them():
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "HEADER-LINE Confidential — Shristyverse"
    doc.sections[0].footer.paragraphs[0].text = "FOOTER-LINE Contract no. 4471"
    doc.add_paragraph("Body")
    doc.add_section()
    doc.sections[1].header.is_linked_to_previous = False
    doc.sections[1].header.paragraphs[0].text = "HEADER-LINE Confidential — Shristyverse"
    doc.add_paragraph("More body")
    text = _parse(_bytes(doc)).text
    assert text.count("HEADER-LINE Confidential") == 1
    assert "FOOTER-LINE Contract no. 4471" in text


def test_footnotes_and_endnotes_are_read():
    doc = Document()
    doc.add_paragraph("A claim.[1]")
    base = _bytes(doc)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            blob = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                blob = blob.replace(
                    b"</Types>",
                    b'<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/></Types>',
                )
            if item.filename == "word/_rels/document.xml.rels":
                blob = blob.replace(
                    b"</Relationships>",
                    b'<Relationship Id="rIdFn" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/></Relationships>',
                )
            zout.writestr(item, blob)
        zout.writestr(
            "word/footnotes.xml",
            f'<?xml version="1.0"?><w:footnotes xmlns:w="{W}">'
            '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
            '<w:footnote w:id="1"><w:p><w:r><w:t>FOOTNOTE-ONE See Tanaka (2025), Table 4.</w:t></w:r></w:p></w:footnote>'
            "</w:footnotes>",
        )
    text = _parse(out.getvalue()).text
    assert "FOOTNOTE-ONE See Tanaka (2025), Table 4." in text
    assert "separator" not in text.lower()


# ── pictures ────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_text_printed_in_a_picture_is_read_right_after_its_paragraph():
    doc = Document()
    doc.add_paragraph("Figure 3 shows the architecture.")
    doc.add_picture(io.BytesIO(_png(400, 200)), width=Inches(3))
    doc.add_paragraph("Closing paragraph")
    reader = Reader({(400, 200): "Gateway -> Router\nRouter -> Vault"})
    out = _parse(_bytes(doc), reader)
    assert "Gateway -> Router\nRouter -> Vault" in out.text
    assert out.text.index("Figure 3") < out.text.index("Gateway -> Router") < out.text.index("Closing paragraph")
    assert out.ocr_used is True
    assert out.parser_meta["pictures_read"] == 1


def test_a_picture_that_says_nothing_adds_nothing_and_does_not_set_ocr_used():
    doc = Document()
    doc.add_paragraph("Body")
    doc.add_picture(io.BytesIO(_png(400, 200)))
    out = _parse(_bytes(doc), Reader({}))
    assert out.text.strip() == "Body" and out.ocr_used is False


def test_what_the_page_already_says_is_not_repeated_from_its_picture():
    doc = Document()
    doc.add_paragraph("Total candidates 283")
    doc.add_picture(io.BytesIO(_png(400, 200)))
    out = _parse(_bytes(doc), Reader({(400, 200): "Total candidates 283\nCSE 115"}))
    assert out.text.count("Total candidates 283") == 1 and "CSE 115" in out.text


def test_without_a_reader_pictures_are_ignored():
    doc = Document()
    doc.add_paragraph("Body")
    doc.add_picture(io.BytesIO(_png(400, 200)))
    assert _parse(_bytes(doc), None).text.strip() == "Body"


def test_an_ocr_server_that_went_away_flags_the_document():
    doc = Document()
    doc.add_paragraph("Body")
    doc.add_picture(io.BytesIO(_png(400, 200)))
    assert _parse(_bytes(doc), Reader({}, unreachable=True)).parser_meta["ocr_unavailable"] is True


def test_the_same_picture_twice_is_read_once_and_its_words_are_indexed_once():
    """A logo repeated down a report must not put the company name in the index forty times."""
    doc = Document()
    png = _png(400, 200)
    for _ in range(2):
        doc.add_picture(io.BytesIO(png))
    reader = Reader({(400, 200): "Shared figure text"})
    out = _parse(_bytes(doc), reader)
    assert len(reader.calls) == 1 and out.text.count("Shared figure text") == 1


def test_section_offsets_still_point_at_their_headings_after_extra_blocks():
    doc = Document()
    doc.add_heading("Intro", level=1)
    doc.add_paragraph("Body one")
    p = doc.add_paragraph("Has a box")
    p._p.append(
        etree.fromstring(
            f'<w:r xmlns:w="{W}" xmlns:v="{V}"><w:pict><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>BOX-TEXT</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r>'
        )
    )
    doc.add_heading("Details", level=1)
    doc.add_paragraph("Body two")
    out = _parse(_bytes(doc))
    for sec in out.sections:
        assert out.text[sec.char_start : sec.char_start + len(sec.heading)] == sec.heading, sec


# ── tracked changes and inline content ───────────────────────────────────────
def _with_runs(xml_inner: str) -> bytes:
    doc = Document()
    doc.add_paragraph("Start.")
    data = _bytes(doc)
    zin = zipfile.ZipFile(io.BytesIO(data))
    files = {n: zin.read(n) for n in zin.namelist()}
    body = files["word/document.xml"].decode("utf-8")
    body = body.replace("Start.</w:t></w:r>", "Start.</w:t></w:r>" + xml_inner, 1)
    files["word/document.xml"] = body.encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zo:
        for n, b in files.items():
            zo.writestr(n, b)
    return out.getvalue()


def test_a_tracked_insertion_is_current_text_and_a_tracked_deletion_is_not():
    # python-docx's Paragraph.text skips <w:ins> runs, so the words a reviewer ADDED were missing from the index.
    ins = '<w:ins w:id="90" w:author="A" w:date="2026-01-01T00:00:00Z"><w:r><w:t xml:space="preserve"> ADDED-WORDS here.</w:t></w:r></w:ins>'
    dele = '<w:del w:id="91" w:author="A" w:date="2026-01-01T00:00:00Z"><w:r><w:delText xml:space="preserve"> REMOVED-WORDS gone.</w:delText></w:r></w:del>'
    text = _parse(_with_runs(ins + dele)).text
    assert "Start. ADDED-WORDS here." in text
    assert "REMOVED-WORDS" not in text


def test_text_inside_an_inline_content_control_and_a_smart_tag_is_read():
    sdt = '<w:sdt><w:sdtContent><w:r><w:t xml:space="preserve"> CONTROL-WORDS kept.</w:t></w:r></w:sdtContent></w:sdt>'
    assert "Start. CONTROL-WORDS kept." in _parse(_with_runs(sdt)).text


def test_a_text_box_is_not_read_twice_by_the_paragraph_text():
    # the text-box lines are added on their own; the paragraph's own text must not also swallow them
    doc = Document()
    p = doc.add_paragraph("Body line.")
    box = etree.fromstring(
        f'<w:r xmlns:w="{W}"><w:pict xmlns:v="{V}"><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>BOX-ONCE</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r>'
    )
    p._p.append(box)
    assert _parse(_bytes(doc)).text.count("BOX-ONCE") == 1
