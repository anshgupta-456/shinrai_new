"""English text is chunked on sentence boundaries, and a chunk never begins or ends in the middle of a word.

Measured 2026-10-16 with a controlled English corpus: an HTML page's paragraph over 1,000 characters came back as
`…procurement office.\nSect` | `ion 4.2 (Confidentiality)…` — the word "Section" cut in half. `_SENT_SPLIT` only knew Japanese
punctuation and `!`/`?`, so English text had NO sentence boundaries and fell through to blind 1,000-character windows; and the
sentences it did find were glued back together without their separating space ("Really?Yes."). The Files "Extracted" view joins
chunks with blank lines, so a reader saw "Sect" and "ion" on different lines and search could match neither.
"""
from __future__ import annotations

import re

from shinrai_ingest.chunker import _Piece, _hard_split_piece, _split_sentences_with_offsets, chunk_text

EN = (
    "Purchase Order PO-2026-4471 was issued on 12 March 2026 by Northwind Logistics Ltd. to Shristy Trading for 300 pump units at $4,250.00 each. "
    "Payment terms are net 30 days; late payments accrue interest at 1.5% per month. Dr. Smith of St. Louis approved it. "
    "K. Tanaka signed report QX-2026-0918 on 18 September 2026. See Fig. 3 and No. 5 for details, e.g. the totals. "
    "Section 4.2 (Confidentiality): neither party shall disclose Confidential Information without consent."
)


def test_english_sentences_are_found_but_abbreviations_decimals_initials_and_list_numbers_do_not_split():
    out = [s.text for s in _split_sentences_with_offsets(EN, 0)]
    assert out[0].endswith("$4,250.00 each.")
    assert "Northwind Logistics Ltd. to Shristy Trading" in out[0], "'Ltd.' + lowercase is not a boundary"
    assert out[1] == "Payment terms are net 30 days; late payments accrue interest at 1.5% per month."
    assert "Dr. Smith of St. Louis approved it." in out
    assert any(s.startswith("K. Tanaka signed report QX-2026-0918") for s in out), "an initial is not a boundary"
    assert any("See Fig. 3 and No. 5 for details, e.g. the totals." in s for s in out)
    assert out[-1].startswith("Section 4.2 (Confidentiality)")
    assert _split_sentences_with_offsets("1. Overview\n2. Terms", 0)[0].text == "1. Overview\n2. Terms", "list numbers are not sentence ends"


def test_japanese_and_question_boundaries_behave_as_before():
    assert [s.text for s in _split_sentences_with_offsets("a。 b。", 0)] == ["a。", "b。"]
    assert [s.text for s in _split_sentences_with_offsets("Really? Yes. Fine!", 0)] == ["Really?", "Yes.", "Fine!"]


def test_packed_sentences_keep_the_space_between_them():
    text = "Really? Yes. Fine! Okay then."
    out = _hard_split_piece(_Piece(text, 0, len(text)), max_chars=100)
    assert [p.text for p in out] == [text], "one buffer, separators intact (it used to read 'Really?Yes.Fine!Okay then.')"


def test_a_long_english_paragraph_never_breaks_inside_a_word():
    para = "\n".join([EN] * 6)
    out = _hard_split_piece(_Piece(para, 0, len(para)), max_chars=300)
    assert len(out) > 3
    for p in out:
        assert para[p.char_start : p.char_end] == p.text, "offsets stay exact"
        assert len(p.text) <= 300
    for a, b in zip(out, out[1:]):
        assert not (a.text[-1].isalnum() and b.text[0].isalnum() and a.char_end == b.char_start), (a.text[-12:], b.text[:12])
    assert not any(re.search(r"\bSect$", p.text) or p.text.startswith("ion 4.2") for p in out)


def test_text_with_no_punctuation_at_all_is_windowed_at_spaces():
    words = " ".join(f"word{i}" for i in range(400))
    out = _hard_split_piece(_Piece(words, 0, len(words)), max_chars=200)
    assert len(out) > 5
    joined = " ".join(p.text for p in out)
    assert joined.split() == words.split(), "no word lost, none broken"
    for p in out:
        assert len(p.text) <= 200 and p.text == p.text.strip()


def test_a_run_with_no_whitespace_still_windows_hard_as_before():
    out = _hard_split_piece(_Piece("あ" * 250, 0, 250), max_chars=100)
    assert [len(p.text) for p in out] == [100, 100, 50]


def test_the_html_page_case_end_to_end():
    paras = [
        "Purchase Order PO-2026-4471 was issued on 12 March 2026 by Northwind Logistics Ltd. for 300 pump units at $4,250.00 each, a total of $1,275,000.00.",
        "Payment terms are net 30 days from delivery; late payments accrue interest at 1.5% per month. Questions: accounts@northwind-logistics.example.",
        "The warranty covers manufacturing defects for twenty-four (24) months from installation. Inspection report QX-2026-0918 was signed by K. Tanaka.",
        "Our R&D team's findings (see https://research.example.org/reports/2026/q3) show a 3.5% improvement in throughput, rising from 1,280 to 1,325 units/hour.",
        "Delivery address: 14 Harbour Street, Suite 8B, Osaka 530-0001. The goods must arrive before 30 October 2026; split shipments require prior written approval.",
        "Section 4.2 (Confidentiality): neither party shall disclose Confidential Information, including pricing, drawings, and customer lists, without consent.",
    ]
    text = "\n".join(paras * 3)  # an HTML page's paragraphs: single newlines, no blank lines (long enough to need splitting)
    chunks = chunk_text(text)
    assert len(chunks) > 1
    body = " ".join((c.primary_content or c.content) for c in chunks)
    for needle in ("Section 4.2 (Confidentiality)", "https://research.example.org/reports/2026/q3", "accounts@northwind-logistics.example", "$1,275,000.00", "QX-2026-0918"):
        assert needle in body, needle
    glued = [c for c in chunks if re.search(r"[a-z]\n\n[a-z]", (c.primary_content or c.content))]
    assert not glued
    for a, b in zip(chunks, chunks[1:]):
        pa, pb = (a.primary_content or a.content), (b.primary_content or b.content)
        assert not (pa[-1].isalpha() and pb[0].islower() and a.char_end == b.char_start), (pa[-10:], pb[:10])
