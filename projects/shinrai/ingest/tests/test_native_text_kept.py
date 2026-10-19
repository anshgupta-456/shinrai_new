"""Native text the OCR merge dropped is put back.

Measured 2026-10-15 on a Placement Brochure page ("Contact Us"): the PDF's text layer holds
`Our Website: https://tnpfot.du.ac.in/`. With OCR on, LiteParse removed the native text it thought OCR covered
(`https://tnpfot`) and OCR did not return it either, so the index said `Our Website:        .du.ac.in/` — the
only link on the page. Comparing the PDF's text layer with the index found exactly that one real loss in 2,178 words.
The fix is a fast native-only pass (no OCR) and a safety net: any native line whose text is NOT in the merged page text
is appended to that page. Nothing already present is repeated.
"""
from __future__ import annotations

from types import SimpleNamespace

from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from tests.fixtures.build_fixtures import build_short_text_pdf

FILLER = " ".join(["Faculty of Technology University of Delhi session notes and placement details"] * 10)


def _item(text, conf=1.0, x=10.0, y=10.0):
    return SimpleNamespace(text=text, x=x, y=y, width=100.0, height=12.0, confidence=conf)


class _Engine:
    def __init__(self, page):
        self._page = page

    def parse(self, _path):  # noqa: ANN001
        return SimpleNamespace(pages=[self._page])


def _parser(monkeypatch, *, merged, native):
    """OCR-on parser (it has an OCR url); the engine answers `merged` with OCR on and `native` with OCR off."""
    calls = {"ocr": 0, "native": 0}

    def engine(self, dpi=None):  # noqa: ANN001
        if self.ocr_server_url:
            calls["ocr"] += 1
            return _Engine(merged)
        calls["native"] += 1
        return _Engine(native)

    monkeypatch.setattr(LiteParseTextParser, "_engine", engine)
    return LiteParseTextParser("http://127.0.0.1:1/ocr"), calls


def test_a_native_line_the_ocr_merge_dropped_is_appended(monkeypatch):
    merged = SimpleNamespace(
        text=f"{FILLER}\n  Our Website:        .du.ac.in/      22",
        text_items=[_item("Our Website:", conf=1.0), _item(".du.ac.in/", conf=0.93)],
    )
    native = SimpleNamespace(
        text=f"{FILLER}\n  Our Website: https://tnpfot.du.ac.in/  22",
        text_items=[_item(FILLER), _item("Our Website: https://tnpfot.du.ac.in/"), _item("22")],
    )
    p, calls = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert "https://tnpfot.du.ac.in/" in doc.text, "the link is back"
    assert doc.text.count(FILLER) == 1, "nothing that was already there is repeated"
    assert calls["native"] >= 1


def test_nothing_is_added_when_the_merged_text_already_has_everything(monkeypatch):
    merged = SimpleNamespace(text=f"{FILLER}\nOur Website: https://tnpfot.du.ac.in/", text_items=[_item("Our Website: https://tnpfot.du.ac.in/")])
    native = SimpleNamespace(text=merged.text, text_items=[_item(FILLER), _item("Our   Website:  https://tnpfot.du.ac.in/")])
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert doc.text == merged.text, "spacing differences are not a loss"


def test_an_overprinted_native_line_is_compared_after_it_is_collapsed(monkeypatch):
    merged = SimpleNamespace(text=f"{FILLER}\nPlacement Brochure", text_items=[_item("Placement Brochure")])
    native = SimpleNamespace(text=merged.text, text_items=[_item(FILLER), _item("PPllaacceemmeenntt BBrroocchhuurree")])
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert "PPllaacceemmeenntt" not in doc.text and doc.text.count("Placement Brochure") == 1


def test_a_failing_native_pass_never_fails_the_document(monkeypatch):
    merged = SimpleNamespace(text=f"{FILLER}\nOur Website:", text_items=[_item("Our Website:")])

    class _Boom:
        def parse(self, _path):  # noqa: ANN001
            raise RuntimeError("native pass exploded")

    def engine(self, dpi=None):  # noqa: ANN001
        return _Engine(merged) if self.ocr_server_url else _Boom()

    monkeypatch.setattr(LiteParseTextParser, "_engine", engine)
    doc = LiteParseTextParser("http://127.0.0.1:1/ocr").parse(build_short_text_pdf(), "brochure.pdf")
    assert doc.text.endswith("Our Website:")


def test_without_an_ocr_server_there_is_no_second_pass(monkeypatch):
    page = SimpleNamespace(text=f"{FILLER}\nplain", text_items=[_item(FILLER)])
    calls = {"n": 0}

    def engine(self, dpi=None):  # noqa: ANN001
        calls["n"] += 1
        return _Engine(page)

    monkeypatch.setattr(LiteParseTextParser, "_engine", engine)
    LiteParseTextParser(ocr=False).parse(build_short_text_pdf(), "doc.pdf")
    assert calls["n"] == 1, "the first pass already IS the native pass"


def test_a_truncated_line_is_repaired_where_it_stands_not_appended_as_an_orphan(monkeypatch):
    """Live 2026-10-16: appended as its own paragraph, `Our Website: https://tnpfot.du.ac.in/` became a 37-character chunk with no
    'Contact Us' around it, and the Assistant could not find 'the website on the Contact Us page'. The truncated line is repaired in
    place, so the link keeps the contact details it belongs to."""
    merged_text = f"Contact Us\nDr. Sangeeta Yadav  sangeeta@fot.du.ac.in\n{FILLER}\n  Our Website:        .du.ac.in/      22\nEnd of page"
    merged = SimpleNamespace(text=merged_text, text_items=[_item("Our Website:"), _item(".du.ac.in/", conf=0.93)])
    native = SimpleNamespace(
        text=merged_text, text_items=[_item(FILLER), _item("Our Website: https://tnpfot.du.ac.in/"), _item("22"), _item("Contact Us")]
    )
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert "Our Website: https://tnpfot.du.ac.in/" in doc.text
    assert ".du.ac.in/      22" not in doc.text.replace("tnpfot.du.ac.in/", ""), "the truncated fragment is gone, not left beside it"
    assert doc.text.count("Our Website") == 1, "repaired, not duplicated"
    lines = doc.text.split("\n")
    i = next(k for k, ln in enumerate(lines) if "tnpfot" in ln)
    assert "End of page" in lines[i + 1] or "22" in lines[i], "it sits where the fragment was, before the end of the page text"
    assert lines[i].startswith("  "), "the line's own indentation is kept"


def test_a_line_with_no_fragment_to_repair_is_still_appended(monkeypatch):
    merged = SimpleNamespace(text=f"{FILLER}\nunrelated closing line", text_items=[_item("unrelated closing line")])
    native = SimpleNamespace(text=merged.text, text_items=[_item(FILLER), _item("Registered office: 3-14-2 Minato Tokyo")])
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert doc.text.endswith("Registered office: 3-14-2 Minato Tokyo")


def test_a_repair_does_not_leave_the_fragments_trailing_punctuation_behind(monkeypatch):
    """Live 2026-10-16: the repaired line read 'https://tnpfot.du.ac.in//' — the cut-short fragment's own '/' survived the splice."""
    merged_text = f"{FILLER}\n  Our Website:        .du.ac.in/      22"
    merged = SimpleNamespace(text=merged_text, text_items=[_item("Our Website:"), _item(".du.ac.in/")])
    native = SimpleNamespace(text=merged_text, text_items=[_item(FILLER), _item("Our Website: https://tnpfot.du.ac.in/"), _item("22")])
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert "Our Website: https://tnpfot.du.ac.in/      22" in doc.text, doc.text[-80:]
    assert "//      22" not in doc.text


def test_overprinted_duplicate_runs_in_the_text_layer_are_not_restored_as_missing_text(monkeypatch):
    """Live 2026-10-16: on an overprinted page the text layer holds the clean line AND a doubled duplicate run of it. Collapsed one item at
    a time the doubled phone numbers kept their digits (too little evidence per item), no longer matched the clean line, and were
    appended as 'dropped' text: `Contact: ++9911 99550066992211774455` sat in the index beside `Contact: +91 9873576873`."""
    clean = f"{FILLER}\nContact: +91 9873576873\nContact: +91 8273363640"
    merged = SimpleNamespace(text=clean, text_items=[_item("Contact: +91 9873576873"), _item("Contact: +91 8273363640")])
    native_items = [
        _item(FILLER),
        _item("Contact: +91 9873576873"),
        _item("Contact: +91 8273363640"),
        # the doubled duplicate runs and some doubled words that establish the page as overprinted
        _item("SStteeuddeenntt CCoooorrddiinnaattoorr"),
        _item("TTrraaiinniinngg PPllaacceemmeenntt OOffffiicceerr"),
        _item("CCoonnttaacctt:: ++9911 99887766554433"),
        _item("Contact: ++9911 88227733336633664400"),
    ]
    native = SimpleNamespace(text=clean, text_items=native_items)
    p, _ = _parser(monkeypatch, merged=merged, native=native)
    doc = p.parse(build_short_text_pdf(), "brochure.pdf")
    assert "++99" not in doc.text and "88227733" not in doc.text, doc.text[-300:]
    assert "Student Coordinator" not in doc.text or doc.text.count("Student Coordinator") == 1
