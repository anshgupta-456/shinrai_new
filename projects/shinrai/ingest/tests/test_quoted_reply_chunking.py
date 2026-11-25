"""A reply quoted with ">" markers is prose, not a table (2026-11-06).

The space-aligned-column rule read the quote marker as a first column: every line of ">    Dear Ken:" /
"> a luncheon keynote address …" starts its text at the same offset after the ">", and a few digits (dates, phone
numbers, amounts) satisfied the digit-row check. The quoted message became ONE atomic "table" chunk (4,050 characters
in the EnronQA corpus — grounding shows a ranked excerpt clipped to 1,200, so the introducer named at character 2,535
never reached the model) plus one "table_row" chunk per quoted line (86 chunks for one e-mail).
"""
from __future__ import annotations

from shinrai_ingest.chunker import _looks_like_table, chunk_text
from shinrai_ingest.table_rows import expand_table_row_chunks

# The shape that broke: the quoted message is ONE paragraph (its blank lines are ">" lines, not empty), each quoted
# paragraph opens with ">" and an indent, and some of those opening lines carry digits.
QUOTED = """>    Dear Ken:
>
>    The Asia Society is organizing a media briefing with
> a luncheon keynote address by the Secretary of State in
> Washington DC that will examine the forthcoming trip.
>
>    On March 14th we hope to secure five sponsors at $10,000 to
> underwrite the costs of this event. Each sponsor will be entitled to
> one seat at the head table and one table of guests at the luncheon.
>
>    Please call Rob at 212-327-9238 until the end of this week,
> after which he will be travelling, or write to him by e-mail.
>
>    The briefers will be Ambassador Frank G. Wisner, Vice Chairman,
> and Dr. Marshall Bouton, Executive Vice President.
>
>    I look forward to hearing from you.
>    Best regards."""

NESTED = """> >Well put...
> >
> >    Driving back from Auburn to Birmingham tonight, obviously
> >disappointed after the 31-7 loss, I kept thinking about the 2 games
> >left in the season and the 3 people who called me on the way."""


def test_a_quoted_message_is_not_a_table():
    assert not _looks_like_table(QUOTED)


def test_nested_quote_markers_are_not_a_table():
    assert not _looks_like_table(NESTED)


def test_a_quoted_message_is_chunked_like_prose():
    chunks = chunk_text(QUOTED)
    assert len(chunks) >= 1
    assert all(len(c.primary_content or c.content) <= 1200 for c in chunks)
    # the line naming the briefers is in a chunk of its own text, not only in an overlap
    assert any("Frank G. Wisner" in (c.primary_content or c.content) for c in chunks)


def test_a_quoted_message_gets_no_table_row_chunks():
    chunks = chunk_text(QUOTED)
    assert len(expand_table_row_chunks(chunks)) == len(chunks)


def test_a_real_table_inside_a_quote_is_still_a_table():
    quoted_table = """> Pricing: (depending on month of delivery)
> June        MB + 11.25
> July        MB + 11.00
> August      MB + 12.00
> September   MB + 12.00"""
    assert _looks_like_table(quoted_table)


def test_a_space_aligned_table_without_quotes_is_still_a_table():
    table = """DATE   BUSINESS DAY   EVENT
5/1    1              Preliminary ATOM reports
5/3    3              Last day for adjustments
5/4    4              Final ATOM reports"""
    assert _looks_like_table(table)


def test_a_pipe_table_in_a_quote_is_still_a_table():
    assert _looks_like_table("> | month | price |\n> | June | 11.25 |\n> | July | 11.00 |")
