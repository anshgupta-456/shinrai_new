"""Text printed INSIDE the pictures of a PDF is read, even on a page that has a text layer.

Measured 2026-10-11 on a 25-page placement brochure: 93% of the visible words reached the index, and the missing 7% was all in
pictures — a conference certificate (paper id, title, authors), a summer-school poster (abstract, program, speakers, venue,
dates), a hackathon banner, a "Google Summer of Code" logo. LiteParse OCRs a page only when its own text is sparse (0 OCR items
on pages with 1,000+ characters of text layer), so text in a picture on an ordinary page was never looked at. The sidecar now
looks: each picture is cropped at a higher resolution and read on its own, the text it carries that the text layer does not is
appended to the page with its box in page coordinates, and junk read off photographs is dropped.
"""
from __future__ import annotations

import io
import types
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
import pytest
from shinrai_ingest.adapters import image_text as it
from shinrai_ingest.adapters import liteparse_text as lt
from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.quality import build_quality_report

# ── fixtures ────────────────────────────────────────────────────────────────────────────────────────────────────────────

CERT = (60.0, 100.0, 300.0, 250.0)  # a certificate: top-left canonical points
POSTER = (320.0, 400.0, 580.0, 700.0)
PHOTO = (60.0, 400.0, 300.0, 560.0)
ICON = (500.0, 20.0, 520.0, 34.0)  # 20 x 14 pt: a bullet, not a picture of text
NATIVE = "The Faculty of Technology students excel globally in AI and embedded systems. " * 3


def _pdf(pages: list[list[tuple[float, float, float, float]]]) -> bytes:
    doc = pdfium.PdfDocument.new()
    for boxes in pages:
        page = doc.new_page(612, 792)
        _, h = page.get_size()
        for x0, y0, x1, y1 in boxes:
            bmp = pdfium.PdfBitmap.new_native(80, 60, pdfium_raw.FPDFBitmap_BGR)
            bmp.fill_rect((30, 120, 220, 255), 0, 0, 80, 60)
            img = pdfium.PdfImage.new(doc)
            img.set_bitmap(bmp)
            img.set_matrix(pdfium.PdfMatrix(x1 - x0, 0, 0, y1 - y0, x0, h - y1))
            page.insert_obj(img)
        page.gen_content()
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _native_page(text: str = NATIVE):
    return types.SimpleNamespace(
        text=text, text_items=[types.SimpleNamespace(text=text, x=10.0, y=10.0, width=500.0, height=12.0, confidence=1.0)]
    )


def _ocr(text: str, x: float, y: float, w: float = 100.0, h: float = 12.0, conf: float = 0.95):
    return types.SimpleNamespace(text=text, x=x, y=y, width=w, height=h, confidence=conf)


class Engine:
    """The library: handed the whole document (upload.pdf) it returns the text layer only; handed a picture's crop
    (image.pdf) it returns what `reads` says that picture holds, in the crop's own points (top-left)."""

    def __init__(self, pages: int, reads: dict[tuple[int, int], list], native: str = NATIVE, unreachable_after: int | None = None):
        self.pages = pages
        self.reads = reads  # (page index, nth picture on it, in size order) -> OCR items
        self.native = native
        self.calls: list[tuple[str, float, float]] = []  # (file name, crop width pt, crop height pt)
        self.unreachable_after = unreachable_after
        self._seen: list[tuple[int, float, float]] = []

    def parse(self, path):  # noqa: ANN001
        path = Path(path)
        doc = pdfium.PdfDocument(str(path))
        try:
            w, h = doc[0].get_size()
            n = len(doc)
        finally:
            doc.close()
        self.calls.append((path.name, w, h))
        if path.name != "image.pdf":
            return types.SimpleNamespace(pages=[_native_page(self.native) for _ in range(n)])
        crops = [c for c in self.calls if c[0] == "image.pdf"]
        if self.unreachable_after is not None and len(crops) > self.unreachable_after:
            raise RuntimeError("OCR failed: OCR failed for all 1 page(s): error sending request: connection refused")
        key = self._key(w, h)
        return types.SimpleNamespace(pages=[types.SimpleNamespace(text=" ".join(i.text for i in self.reads.get(key, [])), text_items=self.reads.get(key, []))])

    @staticmethod
    def _key(w: float, h: float):
        # a picture is told apart by its size on the page
        for name, box in (("CERT", CERT), ("POSTER", POSTER), ("PHOTO", PHOTO)):
            if abs((box[2] - box[0]) - w) < 1.5 and abs((box[3] - box[1]) - h) < 1.5:
                return name
        return "OTHER"


def _parser(engine, monkeypatch, **overrides):
    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 0)  # not under test
    for k, v in overrides.items():
        monkeypatch.setattr(it, k, v)
    parser = LiteParseTextParser("http://127.0.0.1:8829/ocr")
    parser._engine = lambda dpi=None: engine  # type: ignore[method-assign]
    return parser


CERT_TEXT = [
    _ocr("Certificate of Participation", 40.0, 30.0, 150.0),
    _ocr("Paper Id:1571179093", 50.0, 60.0, 120.0),
    _ocr("IEEE Microwaves, Antennas and Propagation Conference 2025", 10.0, 90.0, 220.0),
]
POSTER_TEXT = [_ocr("ABSTRACT", 10.0, 20.0, 60.0), _ocr("Dates: October 06-10, 2025", 100.0, 20.0, 140.0), _ocr("Venue: Delhi, India", 100.0, 60.0, 120.0)]
PHOTO_JUNK = [_ocr("STCAR", 20.0, 20.0, conf=0.52), _ocr("IRRAKNESEP", 30.0, 90.0, conf=0.54), _ocr("TEPRERE", 90.0, 99.0, conf=0.51), _ocr("10", 150.0, 40.0, conf=0.75)]


# ── the pass itself ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_text_in_a_picture_is_appended_to_the_page_that_has_a_text_layer(monkeypatch):
    engine = Engine(1, {(0, 0): []}, native=NATIVE)
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "brochure.pdf")
    assert "Certificate of Participation" in doc.text
    assert "Paper Id:1571179093" in doc.text
    assert doc.text.index("embedded systems") < doc.text.index("Certificate of Participation"), "the text layer first, then the pictures"
    assert doc.ocr_used is True
    assert doc.parser_meta["image_text_pages"] == [1]
    assert doc.parser_meta["images_read"] == 1


def test_a_picture_reads_in_its_own_lines_top_to_bottom_left_to_right(monkeypatch):
    items = [
        _ocr("right", 120.0, 30.0, 60.0),
        _ocr("left", 10.0, 31.0, 60.0),
        _ocr("second line", 10.0, 70.0, 100.0),
        _ocr("title", 60.0, 5.0, 60.0),
    ]
    engine = Engine(1, {})
    engine.reads = {"CERT": items}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    tail = doc.text[doc.text.index("embedded systems") :]
    assert tail.split("\n\n")[-1].split("\n") == ["title", "left right", "second line"]


def test_the_boxes_are_in_page_coordinates_so_a_citation_can_highlight_them(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": [_ocr("Certificate of Participation", 40.0, 30.0, 150.0, 14.0), _ocr("Paper Id:1571179093", 50.0, 60.0, 120.0, 14.0)]}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    boxes = {r.content: r.bbox for r in doc.layout_regions if r.content in {"Certificate of Participation", "Paper Id:1571179093"}}
    x0, y0 = CERT[0], CERT[1]
    assert boxes["Certificate of Participation"] == pytest.approx([x0 + 40.0, y0 + 30.0, x0 + 190.0, y0 + 44.0], abs=1.0)
    assert boxes["Paper Id:1571179093"] == pytest.approx([x0 + 50.0, y0 + 60.0, x0 + 170.0, y0 + 74.0], abs=1.0)


def test_junk_read_off_a_photograph_is_not_indexed(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"PHOTO": PHOTO_JUNK, "CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[PHOTO, CERT]]), "x.pdf")
    assert "IRRAKNESEP" not in doc.text and "STCAR" not in doc.text
    assert "Certificate of Participation" in doc.text
    assert doc.parser_meta["images_read"] == 2, "both were looked at; only the certificate said anything"


def test_a_picture_with_a_single_weak_reading_says_nothing(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": [_ocr("Hello", 10.0, 10.0, conf=0.8)]}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert "Hello" not in doc.text
    assert doc.parser_meta["image_text_pages"] == []


def test_a_weak_item_next_to_strong_ones_is_dropped_but_the_strong_ones_stay(monkeypatch):
    items = CERT_TEXT + [_ocr("Gegwtwwrehe", 10.0, 120.0, conf=0.59)]
    engine = Engine(1, {})
    engine.reads = {"CERT": items}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert "Gegwtwwrehe" not in doc.text and "Paper Id:1571179093" in doc.text


def test_one_long_confident_line_is_enough_for_a_logo_or_a_banner(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": [_ocr("Google Summer of Code", 10.0, 10.0, 160.0, conf=0.97)]}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert "Google Summer of Code" in doc.text


def test_what_the_text_layer_already_says_is_not_repeated(monkeypatch):
    engine = Engine(1, {}, native=NATIVE + " Paper Id:1571179093 ")
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert doc.text.count("Paper Id:1571179093") == 1
    assert "Certificate of Participation" in doc.text


def test_a_page_with_no_pictures_is_not_looked_at_again(monkeypatch):
    engine = Engine(2, {})
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[], [CERT]]), "x.pdf")
    crops = [c for c in engine.calls if c[0] == "image.pdf"]
    assert len(crops) == 1
    assert doc.parser_meta["image_text_pages"] == [2]


def test_a_bullet_or_icon_is_not_a_picture_of_text(monkeypatch):
    engine = Engine(1, {})
    doc = _parser(engine, monkeypatch).parse(_pdf([[ICON, CERT]]), "x.pdf")
    assert len([c for c in engine.calls if c[0] == "image.pdf"]) == 1
    assert doc.parser_meta["images_found"] == 1


def test_a_picture_the_page_ocr_already_read_is_not_read_again(monkeypatch):
    """LiteParse OCR'd this page (a scan or a sparse page): 5 OCR items sit inside the picture."""
    inside = [types.SimpleNamespace(text=f"word{k}", x=CERT[0] + 10 + 15 * k, y=CERT[1] + 20.0, width=12.0, height=10.0, confidence=0.9) for k in range(5)]

    class Scanned(Engine):
        def parse(self, path):  # noqa: ANN001
            out = super().parse(path)
            if Path(path).name != "image.pdf":
                out.pages[0].text_items = inside
            return out

    engine = Scanned(1, {})
    engine.reads = {"CERT": CERT_TEXT}
    _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert [c for c in engine.calls if c[0] == "image.pdf"] == []


def test_pictures_are_read_largest_first_and_only_as_many_as_allowed(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": CERT_TEXT, "POSTER": POSTER_TEXT}
    doc = _parser(engine, monkeypatch, IMAGE_OCR_MAX_IMAGES=1).parse(_pdf([[CERT, POSTER]]), "x.pdf")
    crops = [c for c in engine.calls if c[0] == "image.pdf"]
    assert len(crops) == 1
    assert abs(crops[0][1] - (POSTER[2] - POSTER[0])) < 1.5, "the poster is bigger than the certificate"
    assert "ABSTRACT" in doc.text and "Certificate of Participation" not in doc.text
    assert doc.parser_meta["image_ocr_truncated"] is True


def test_the_pass_has_a_wall_clock_budget(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch, IMAGE_OCR_BUDGET_S=0.0).parse(_pdf([[CERT]]), "x.pdf")
    assert [c for c in engine.calls if c[0] == "image.pdf"] == []
    assert doc.parser_meta["image_ocr_truncated"] is True


def test_the_pass_can_be_switched_off(monkeypatch):
    engine = Engine(1, {})
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch, IMAGE_OCR_MAX_IMAGES=0).parse(_pdf([[CERT]]), "x.pdf")
    assert [c for c in engine.calls if c[0] == "image.pdf"] == []
    assert "Certificate" not in doc.text


def test_without_an_ocr_server_no_picture_is_read(monkeypatch):
    engine = Engine(1, {})
    monkeypatch.setattr(lt, "OCR_RESCUE_MAX_PAGES", 0)
    parser = LiteParseTextParser(None)
    parser._engine = lambda dpi=None: engine  # type: ignore[method-assign]
    parser.parse(_pdf([[CERT]]), "x.pdf")
    assert [c for c in engine.calls if c[0] == "image.pdf"] == []


def test_an_ocr_server_that_goes_away_mid_pass_ends_the_pass_and_says_so(monkeypatch):
    engine = Engine(1, {}, unreachable_after=1)
    engine.reads = {"POSTER": POSTER_TEXT, "CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[POSTER, CERT, PHOTO]]), "x.pdf")
    assert "ABSTRACT" in doc.text, "what was read before the server went away is kept"
    assert len([c for c in engine.calls if c[0] == "image.pdf"]) == 2, "one more attempt, then it stops"
    assert doc.parser_meta["ocr_unavailable"] is True, "so the document is read again when OCR is back"


def test_a_crop_is_never_asked_for_at_an_unbounded_size(monkeypatch):
    engine = Engine(1, {})
    big = (0.0, 0.0, 612.0, 792.0)
    _parser(engine, monkeypatch).parse(_pdf([[big]]), "x.pdf")
    crops = [c for c in engine.calls if c[0] == "image.pdf"]
    # the crop PDF is the picture's own size in points, whatever resolution it was rendered at
    assert all(abs(c[1] - 612.0) < 1.5 and abs(c[2] - 792.0) < 1.5 for c in crops)


def test_a_page_sized_background_behind_a_full_text_layer_is_not_read(monkeypatch):
    """A slide or page whose whole background is one picture, with plenty of text on top, is not a picture OF text."""
    engine = Engine(1, {})
    _parser(engine, monkeypatch).parse(_pdf([[(0.0, 0.0, 612.0, 792.0)]]), "x.pdf")
    assert [c for c in engine.calls if c[0] == "image.pdf"] == []


# ── what the quality card makes of it ───────────────────────────────────────────────────────────────────────────────────


def test_a_page_whose_pictures_were_read_counts_as_read(monkeypatch):
    engine = Engine(1, {}, native="Faculty of Technology")  # a title and a picture
    engine.reads = {"CERT": CERT_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[CERT]]), "x.pdf")
    assert doc.parser_meta["ocr_pages"] == [1]
    q = build_quality_report(ocr_used=doc.ocr_used, page_count=doc.page_count, parser_meta=doc.parser_meta, text=doc.text, page_segments=doc.segments)
    assert q["empty_pages"] == []
    assert q["image_text_pages"] == [1]


def test_a_card_without_image_text_is_unchanged():
    q = build_quality_report(ocr_used=False, page_count=1, parser_meta={"chars_per_page": [900]})
    assert "image_text_pages" not in q


def test_pictures_are_appended_in_page_order_not_in_the_order_they_were_read(monkeypatch):
    """The poster is read first (it is bigger) but sits lower on the page than the certificate: the page reads top to bottom."""
    engine = Engine(1, {})
    engine.reads = {"CERT": CERT_TEXT, "POSTER": POSTER_TEXT}
    doc = _parser(engine, monkeypatch).parse(_pdf([[POSTER, CERT]]), "x.pdf")
    assert doc.text.index("Certificate of Participation") < doc.text.index("ABSTRACT")


def test_read_images_reads_nothing_when_switched_off(monkeypatch):
    monkeypatch.setattr(it, "IMAGE_OCR_MAX_IMAGES", 0)
    pdf = pdfium.PdfDocument(_pdf([[CERT]]))
    calls = []
    reads, report = it.read_images(
        [it.PageImage(0, CERT)], pdf, lambda dpi: calls.append(dpi), already_read=lambda im: False, is_unreachable=lambda e: False
    )
    pdf.close()
    assert reads == [] and calls == [] and report.read == 0
