"""An e-mail's header block belongs with the message it introduces.

Found 2026-11-06 by the Corporate RAG eval (EnronQA, testdata/evals/corporate_rag_result.md):
the W3.2 KV rule turned every line of a ``From: / Sent: / To: / Subject:`` block into its own
atomic chunk, so "Sent: Wednesday, November 14, 2001 3:22 PM" was indexed as a 40-character
chunk with no sender and no message — 21 of 37 wrong answers traced back to that. A header
block is now packed like prose with the body that follows; invoice/form KV lines
(``合計: 1,234``) keep the W3.2 behavior. No LLM.
"""
from __future__ import annotations

from shinrai_ingest.chunk_meta import extract_chunk_meta
from shinrai_ingest.chunker import _looks_like_email_header, _looks_like_table, chunk_parsed, chunk_sections
from shinrai_ingest.table_rows import expand_table_row_chunks
from shinrai_ingest.document_ir import classify_block
from shinrai_ingest.types import ParsedDocument, TextSegment


def _doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))],
    )


FORWARDED = (
    "Diane,\n"
    "Below is a list of gas trades that Settlements is trying to reconcile. "
    "Can you give me any more information on them?\n\n"
    "Thanks.\n\n"
    " -----Original Message-----\n"
    "From: \tRivera, Alma\n"
    "Sent:\tWednesday, November 14, 2001 3:22 PM\n"
    "To:\tOkafor, Ben; Lindqvist, Petra\n"
    "Cc:\tMorgan, Hal\n"
    "Subject:\tNorthgate Energy Trades\n\n"
    "Ben & Petra,\n\n"
    "Here are the trades that Northgate claims are not theirs.\n\n"
    "N67489.4\nN67489.5\nN91852.1"
)


def _holding(chunks, needle: str):
    hits = [c for c in chunks if needle in c.primary_content]
    assert hits, f"{needle!r} is in no chunk"
    return hits[0]


def test_forwarded_header_stays_with_its_sender_and_message():
    for chunker in (chunk_parsed, chunk_sections):
        chunks = chunker(_doc(FORWARDED), max_chars=1000, overlap=200)
        hit = _holding(chunks, "Sent:\tWednesday, November 14, 2001 3:22 PM")
        assert "From: \tRivera, Alma" in hit.primary_content
        assert "Subject:\tNorthgate Energy Trades" in hit.primary_content
        assert "Here are the trades that Northgate claims are not theirs." in hit.content


def test_a_reply_and_its_forwarded_message_are_two_chunks_not_one_per_header_line():
    chunks = chunk_sections(_doc(FORWARDED), max_chars=1000, overlap=200)
    assert len(chunks) == 2
    assert chunks[0].primary_content.startswith("Diane,")
    assert chunks[1].primary_content.startswith("-----Original Message-----")


def test_header_lines_as_separate_paragraphs_are_glued():
    # .docx / .eml exports put each header line in its own paragraph.
    text = (
        "From: Rivera, Alma\n\n"
        "Sent: Wednesday, November 14, 2001 3:22 PM\n\n"
        "To: Okafor, Ben\n\n"
        "Subject: Northgate Energy Trades\n\n"
        "Here are the trades that Northgate claims are not theirs."
    )
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=200)
    hit = _holding(chunks, "Sent: Wednesday, November 14, 2001 3:22 PM")
    assert "From: Rivera, Alma" in hit.primary_content
    assert "Here are the trades" in hit.primary_content
    assert len(chunks) == 1


def test_japanese_header_block():
    text = (
        "差出人: 山田 太郎\n送信日時: 2026年4月3日 10:15\n宛先: 佐藤 花子\n件名: 見積書の件\n\n"
        "お世話になっております。見積書を添付いたします。"
    )
    chunks = chunk_parsed(_doc(text), max_chars=1000, overlap=0)
    assert len(chunks) == 1
    assert "送信日時: 2026年4月3日 10:15" in chunks[0].primary_content
    assert "見積書を添付" in chunks[0].primary_content


def test_spans_still_slice_the_source():
    chunks = chunk_parsed(_doc(FORWARDED), max_chars=1000, overlap=0)
    # The packer joins stripped paragraphs (pre-existing), so compare whitespace-normalized text.
    norm = lambda s: " ".join(s.split())  # noqa: E731
    for c in chunks:
        assert norm(FORWARDED[c.char_start : c.char_end]) == norm(c.primary_content)


def test_a_forwarded_header_starts_a_chunk_instead_of_ending_the_previous_one():
    # Greedy packing used to append the header to the PREVIOUS message's chunk when it still fit, and the message it
    # introduces began the next chunk (eval: "Frank Hayden ... sent on Monday, October 15, 2001 at 1:12 PM" lost).
    reply = "I think the only other solution is to post two curves, one with an SP and one with PR. " * 7
    text = (
        f"{reply.strip()}\n\nPL\n\n"
        " -----Original Message-----\n"
        "From: \tHayden, Frank\n"
        "Sent:\tMonday, October 15, 2001 1:12 PM\n"
        "To:\tGillis, Brian\n"
        "Subject:\tVAR PROBLEM & SHORT FUSE\n\n"
        "Brian,\nPlease help us resolve the issue around curve GD-AECOCD/FRWKD.\n\n"
        + "The issue is that this curve is only for risk type SP and has prices for one reference date only. " * 4
    )
    assert len(text) > 1000  # the old greedy packing has to split somewhere
    for chunker in (chunk_parsed, chunk_sections):
        chunks = chunker(_doc(text), max_chars=1000, overlap=200)
        hit = _holding(chunks, "Sent:\tMonday, October 15, 2001 1:12 PM")
        assert hit.primary_content.lstrip().startswith("-----Original Message-----")
        assert "Please help us resolve the issue around curve" in hit.primary_content
        assert "post two curves" not in hit.primary_content


def test_an_outlook_header_with_tabs_is_not_a_table():
    # Outlook writes "Sent:\tMonday, …": the tab-joined-cells table rule read the header chunk as a table and the row
    # expander indexed "Sent:" / "To:" / "Brian," as separate one-line row chunks — the fragmentation, back again.
    text = (
        "-----Original Message-----\nFrom: \tHayden, Frank\nSent:\tMonday, October 15, 2001 1:12 PM\n"
        "To:\tGillis, Brian\nCc:\tCuilla, Martin; Love, Phillip M.\nSubject:\tVAR PROBLEM & SHORT FUSE\n"
        "Importance:\tHigh\n\nBrian,\nPlease help us resolve the issue around curve:\n\nGD-AECOCD/FRWKD"
    )
    assert not _looks_like_table(text)
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=200)
    assert len(expand_table_row_chunks(chunks)) == len(chunks) == 1


def test_a_real_tab_table_still_expands_into_rows():
    text = "Item\tQty\tPrice\nBolt M6\t100\t12.50\nNut M6\t100\t4.20"
    assert _looks_like_table(text)
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=0)
    assert len(expand_table_row_chunks(chunks)) > len(chunks)


# ── W3.2 must hold for the documents it was written for ──

def test_invoice_lines_without_a_sender_stay_atomic():
    text = "Date: 2026-01-05\nTo: ACME Corp\n合計: 1,234"
    assert not _looks_like_email_header(text)
    prim = [c.primary_content for c in chunk_parsed(_doc(text), max_chars=1000, overlap=0)]
    assert prim == ["Date: 2026-01-05", "To: ACME Corp", "合計: 1,234"]


def test_shipping_from_to_is_not_an_email():
    text = "From: Tokyo warehouse\nTo: Osaka branch\nWeight: 12 kg"
    assert not _looks_like_email_header(text)


def test_mostly_amounts_with_a_from_line_stay_atomic():
    text = (
        "From: VanArsdel Ltd.\nDate: 2026-03-31\n小計: 1,000\n消費税: 100\n"
        "合計: 1,100\n支払期限: 4月30日"
    )
    assert not _looks_like_email_header(text)
    prim = [c.primary_content for c in chunk_parsed(_doc(text), max_chars=1000, overlap=0)]
    assert "合計: 1,100" in prim


def test_a_lone_date_line_is_still_kv():
    text = "The report follows.\n\nDate: 2026-01-05\n\nRevenue grew."
    prim = [c.primary_content for c in chunk_parsed(_doc(text), max_chars=1000, overlap=0)]
    assert "Date: 2026-01-05" in prim


def test_document_ir_calls_a_header_block_a_paragraph():
    block = "From: Rivera, Alma\nSent: Wednesday, November 14, 2001 3:22 PM\nTo: Okafor, Ben\nSubject: Trades"
    assert classify_block(block) == "paragraph"
    assert classify_block("合計: 1,234") == "kv"


def test_chunk_meta_does_not_cue_a_header_chunk_as_a_form_line():
    chunk = chunk_parsed(_doc("From: Rivera, Alma\nSent: Wednesday, November 14, 2001 3:22 PM\nTo: Okafor, Ben\nSubject: Trades\n\nOK."), max_chars=1000, overlap=0)[0]
    assert extract_chunk_meta(chunk)["block_type"] == "prose"


# Lotus Notes headers, one line per paragraph as a .docx export writes them (EnronQA, 2026-11-06): an empty "cc:"
# line broke the run of header lines, and a forward names its sender on a bare line above "To:", with no "From:".
NOTES_REPLY = (
    "From:  Eric Bass @ ECT                           06/30/2000 10:23 AM\n\n"
    "To: Shanna Husser/Corp/Enron@Enron\n\n"
    "cc:\n\n"
    "Subject: Cancun\n\n"
    "check out this site.  louise starts school aug 14, so if we all go it would have to be before then."
)
NOTES_FORWARD = (
    "Shanna Husser@ENRON\n\n"
    "06/30/2000 10:40 AM\n\n"
    "To: Eric Bass/HOU/ECT@ECT\n\n"
    "cc:\n\n"
    "Subject: Re: Cancun\n\n"
    "Looks nice.  I just had my meeting with my V.P.- looks like I will be doing my next rotation through EES tax."
)


def test_an_empty_cc_line_does_not_break_a_notes_header():
    chunks = chunk_sections(_doc(NOTES_REPLY), max_chars=1000, overlap=200)
    hit = _holding(chunks, "Subject: Cancun")
    assert "From:  Eric Bass @ ECT" in hit.primary_content
    assert "To: Shanna Husser/Corp/Enron@Enron" in hit.primary_content
    assert "check out this site." in hit.primary_content
    assert len(chunks) == 1


def test_a_notes_forward_with_to_and_subject_is_a_header():
    assert _looks_like_email_header("To: Eric Bass/HOU/ECT@ECT\ncc:\nSubject: Re: Cancun")
    chunks = chunk_sections(_doc(NOTES_FORWARD), max_chars=1000, overlap=200)
    hit = _holding(chunks, "Subject: Re: Cancun")
    assert "To: Eric Bass/HOU/ECT@ECT" in hit.primary_content
    assert "I just had my meeting with my V.P." in hit.primary_content


def test_to_and_subject_among_mostly_amounts_stay_atomic():
    text = "To: ACME Corp\nSubject: Invoice 1042\nAmount: 1,234\nDue: 2026-04-30\n合計: 1,234"
    assert not _looks_like_email_header(text)


def test_a_lone_cc_line_is_left_alone():
    text = "The minutes follow.\n\ncc:\n\nRevenue grew."
    chunks = chunk_sections(_doc(text), max_chars=1000, overlap=0)
    assert any("Revenue grew." in c.primary_content for c in chunks)


def test_only_an_empty_copy_line_joins_a_header_run():
    """An empty "Remarks:" on a form is not a header line: From/Date around it stay the form's atomic lines."""
    text = "From: Tokyo warehouse\n\nRemarks:\n\nDate: 2026-01-05\n\n合計: 1,234"
    prim = [c.primary_content for c in chunk_parsed(_doc(text), max_chars=1000, overlap=0)]
    assert "From: Tokyo warehouse" in prim
    assert "Date: 2026-01-05" in prim
