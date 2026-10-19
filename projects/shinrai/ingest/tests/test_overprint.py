"""Overprinted ("fake bold") text: a PDF that draws every glyph twice, a hair apart.

Measured 2026-10-15 on a Placement Brochure exported from a design tool: the text layer itself reads
"PPllaacceemmeenntt BBrroocchhuurree"; LiteParse merges most duplicate runs but leaves the rest, so the index held
"Pllaacceemmeenntt B / P Brroocchhuurree" — unsearchable words in the document's own title. The collapse is conservative:
only Latin-letter tokens that are unmistakably doubled, and NEVER a token with a digit ("1100" is a number, not "10").
"""
from __future__ import annotations

import pytest
from shinrai_ingest.text_hygiene import collapse_overprint


def test_a_fully_doubled_word_is_collapsed():
    assert collapse_overprint("PPllaacceemmeenntt BBrroocchhuurree") == "Placement Brochure"


def test_a_word_whose_first_glyph_lost_its_twin_is_collapsed_too():
    # the shape LiteParse leaves behind: the first letter single, every other one doubled
    assert collapse_overprint("Pllaacceemmeenntt B") == "Placement B"
    assert collapse_overprint("P Brroocchhuurree") == "P Brochure"


def test_short_doubled_words_and_punctuation_follow_on_a_line_that_is_clearly_overprinted():
    assert collapse_overprint("TTOOGGEETTHHEERR,, WWEE BBUUIILLDD TTHHEE FFUUTTUURREE -- OONNEE EEQQUUAATTIIOONN,,") == (
        "TOGETHER, WE BUILD THE FUTURE - ONE EQUATION,"
    )


def test_a_short_pair_alone_on_an_ordinary_line_is_left_alone():
    # no long doubled token on the line → nothing says this line is overprinted
    assert collapse_overprint("Seeing is believing: AA batteries, see page 2") == "Seeing is believing: AA batteries, see page 2"
    assert collapse_overprint("ssee ttoo") == "ssee ttoo"


@pytest.mark.parametrize("text", ["22002266--22002277", "1100 units at 4400 yen", "Q11 0022", "Ref AA11BB22"])
def test_tokens_with_digits_are_never_touched_even_on_an_overprinted_line(text):
    assert collapse_overprint(text) == text
    line = f"PPllaacceemmeenntt {text}"
    assert collapse_overprint(line) == f"Placement {text}"


@pytest.mark.parametrize(
    "text",
    [
        "Mississippi bookkeeper committee", "aaaaaa zzzzzz", "Little Rock; Bellevue; Tennessee",
        "The quick brown fox", "東京都千代田区 業務委託契約書", "ＡＡＢＢＣＣ", "a--b--c", "Aachen Aarhus Zzyzx",
    ],
)
def test_ordinary_text_is_untouched(text):
    assert collapse_overprint(text) == text


def test_layout_whitespace_and_line_breaks_survive():
    src = "  Faculty of Technology\n    PPllaacceemmeenntt   BBrroocchhuurree\n\n   Session 2026-2027"
    assert collapse_overprint(src) == "  Faculty of Technology\n    Placement   Brochure\n\n   Session 2026-2027"


def test_collapse_is_idempotent():
    once = collapse_overprint("PPllaacceemmeenntt BBrroocchhuurree")
    assert collapse_overprint(once) == once


# ── wired into the parser ────────────────────────────────────────────────────
from types import SimpleNamespace

from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from tests.fixtures.build_fixtures import build_short_text_pdf


class _Engine:
    def __init__(self, page):
        self._page = page

    def parse(self, _path):  # noqa: ANN001
        return SimpleNamespace(pages=[self._page])


def test_the_parser_hands_on_the_collapsed_text_and_regions(monkeypatch):
    filler = " ".join(["Faculty of Technology University of Delhi session notes"] * 12)
    item = SimpleNamespace(text="PPllaacceemmeenntt BBrroocchhuurree", x=10.0, y=10.0, width=200.0, height=20.0, confidence=1.0)
    page = SimpleNamespace(text=f"PPllaacceemmeenntt BBrroocchhuurree\n{filler}", text_items=[item])
    monkeypatch.setattr(LiteParseTextParser, "_engine", lambda self, dpi=None: _Engine(page))
    doc = LiteParseTextParser(ocr=False).parse(build_short_text_pdf(), "brochure.pdf")
    assert doc.text.startswith("Placement Brochure\n")
    assert "PPllaacceemmeenntt" not in doc.text
    assert [r.content for r in doc.layout_regions] == ["Placement Brochure"], "boxes are matched on the same text the chunks carry"
    seg = doc.segments[0]
    assert doc.text[seg.char_start:seg.char_end].startswith("Placement Brochure"), "page offsets are computed from the collapsed text"


def test_a_doubled_email_address_is_restored():
    # Contact page of the brochure: the layer holds every address twice over.
    assert collapse_overprint("ssaattyyaammjjeeeeiisscc@@ccee..dduu..aacc..iinn") == "satyamjeeisc@ce.du.ac.in"
    assert collapse_overprint("vveerrmmaa..hhaarrsshh00000044@@ccee..dduu..aacc..iinn") == "verma.harsh0004@ce.du.ac.in"
    assert collapse_overprint("EEmmaaiill:: ssaannggeeeettaa@@ffoott..dduu..aacc..iinn") == "Email: sangeeta@fot.du.ac.in"


@pytest.mark.parametrize(
    "text",
    ["aa11bb22@cc..dd", "1122@@3344", "ID 11223344", "AABBCC11", "ref@@44", "sheet 2200@@1100 end"],
)
def test_a_token_with_digits_or_an_at_sign_needs_many_distinct_doubled_letters(text):
    """Fewer than four distinct doubled letters is not evidence of overprinting, so numbers and short codes are safe."""
    assert collapse_overprint(text) == text


# ── icon-font residue ────────────────────────────────────────────────────────
from shinrai_ingest.text_hygiene import strip_icon_glyphs


def test_control_codes_and_private_use_icons_are_removed():
    # a LaTeX résumé's FontAwesome phone/mail icons: C1 control codes (U+0083) and private-use code points (U+F095)
    assert strip_icon_glyphs("Ansh Gupta\n    \x83 +91 9311522763 | \uf0e0 a@b.com") == "Ansh Gupta\n     +91 9311522763 |  a@b.com"


def test_real_text_is_never_touched_by_the_icon_filter():
    for text in ["日本語のテキスト、数字２０２６", "naïve café § 4.2 — “quoted” €5 ©", "tab\tand\nnewline", "ﬁnal ligature ﬂ", "🙂 emoji stays"]:
        assert strip_icon_glyphs(text) == text


def test_the_parser_drops_icon_glyphs_from_text_and_regions(monkeypatch):
    filler = " ".join(["Backend and Software Engineer with experience building distributed systems"] * 8)
    item = SimpleNamespace(text="\x83 +91 9311522763", x=10.0, y=10.0, width=100.0, height=12.0, confidence=1.0)
    page = SimpleNamespace(text=f"Ansh Gupta\n\x83 +91 9311522763 | \uf0e0 a@b.com\n{filler}", text_items=[item])
    monkeypatch.setattr(LiteParseTextParser, "_engine", lambda self, dpi=None: _Engine(page))
    doc = LiteParseTextParser(ocr=False).parse(build_short_text_pdf(), "cv.pdf")
    assert "\x83" not in doc.text and "\uf0e0" not in doc.text
    assert "+91 9311522763" in doc.text
    assert [r.content for r in doc.layout_regions] == [" +91 9311522763"]


def test_doubled_phone_numbers_are_restored_only_on_a_page_that_is_plainly_overprinted():
    page = (
        "PPllaacceemmeenntt BBrroocchhuurree\nSStteeuuddeenntt CCoooorrddiinnaattoorr\nTTrraaiinniinngg PPllaacceemmeenntt OOffffiicceerr\n"
        "Contact: ++9911 88227733336633664400\nContact: ++9911 88118811005566991166"
    )
    out = collapse_overprint(page)
    assert "Contact: +91 8273363640" in out and "Contact: +91 8181056916" in out, out
    # a page with no doubled words keeps every digit exactly as printed
    plain = "Order 112233 shipped. Call ++9911 88227733336633664400 or ref 445566."
    assert collapse_overprint(plain) == plain
    # one doubled word is not enough evidence to touch numbers
    one = "PPllaacceemmeenntt notes. Ref 112233 and 445566."
    assert collapse_overprint(one) == "Placement notes. Ref 112233 and 445566."
