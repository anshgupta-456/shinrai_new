"""A page whose text runs sideways to the way it is displayed came back cut at every line wrap ("Quarterl\ny  re\nview").

Measured 2026-10-16: the words were all in the PDF's text layer (pdfium reads the line whole) but LiteParse's grid layout
fragments sideways text, so a search for "Quarterly review" found nothing. When the two reads hold the same letters and the
layout read is in tiny pieces while the native one is in whole lines, the native line is the better text.
"""
from shinrai_ingest.adapters.liteparse_text import defragment_page

WHOLE = "Quarterly review: order PO-2026-4471, total $1,275,000.00, contact accounts@northwind.example, ship before 30 October 2026."
CUT = "Quarterl\ny     re\n    view\n    :   ord\n    er     PO-2\n    026\n    -447\n    1,     total $\n    1,275\n    ,000.00\n    ,     contact accou\n    nts@northw\n    ind\n    .exampl\n    e,     sh\n    ip     be\n    fore   30 Oct\n    ober   2026."


def test_cut_up_sideways_text_is_replaced_by_the_whole_lines():
    assert defragment_page(CUT, WHOLE) == WHOLE


def test_a_normal_page_is_never_touched():
    page = "Heading\nA short line\nAnother short line\nTotal 42"
    assert defragment_page(page, page.replace("\n", "\r\n")) == page


def test_different_letters_mean_the_native_text_is_not_the_same_page():
    assert defragment_page(CUT, "Completely different text on this page, long enough to count as lines of text here.") == CUT


def test_empty_native_text_changes_nothing():
    assert defragment_page(CUT, "") == CUT



def test_a_sideways_displayed_pdf_page_is_read_in_whole_lines():
    from pathlib import Path
    from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser

    data = (Path(__file__).parent / "fixtures" / "sideways_page.pdf").read_bytes()
    text = LiteParseTextParser().parse(data, "sideways_page.pdf").text
    assert "Quarterly review: order PO-2026-4471" in text and "accounts@northwind.example" in text
