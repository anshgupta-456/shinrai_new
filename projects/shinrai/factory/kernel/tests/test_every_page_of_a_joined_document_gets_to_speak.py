"""A joined document's text budget belongs to all its pages, not to the first ones.

MEASURED 2026-09-14 on 452-260702-100-KS-452, a three-page fax whose page 1 draws two
plates side by side. Once the splitter did its job the document modelled FOUR parts --
and the joined `ocr_text` came back holding two `[page 1]` marks and nothing else:

    page marks: ['[page 1]', '[page 1]']
    '穴': False        # the hole callout
    'Hole:': False

The join was truncated to 4000 characters AFTER concatenation, so page 1's two verbose
crops consumed the entire budget and pages 2 and 3 contributed not one character. Those
are the `t3.2 Z曲げ` and `t3.2 L曲げ` pages -- the bend word, the gauge and the hole
callouts all live there -- so the more parts a sheet had, the more of it went silent.
First-come-first-served is the wrong rule for a shared budget.

The rule here: every page that read something keeps its label and a fair share of the
room. A page that needs less than its share donates the remainder to the pages that
need more, so nothing is wasted and no page is cut out entirely.
"""
from __future__ import annotations

from factory_kernel.page_catalog import PAGE_TEXT_CAP, _fair_share


def test_text_that_fits_is_untouched() -> None:
    pages = ["short one", "short two", "short three"]
    assert _fair_share(pages, PAGE_TEXT_CAP) == pages


def test_no_page_is_silenced_by_the_pages_before_it() -> None:
    """The defect exactly: two long pages ahead of the ones that matter."""
    pages = ["A" * 5000, "B" * 5000, "C" * 900, "D" * 900]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    assert all(len(t) > 0 for t in out), [len(t) for t in out]
    assert "C" in out[2] and "D" in out[3], "the later pages must still speak"


def test_a_short_page_keeps_everything_it_read() -> None:
    """`t3.2 L曲げ ℓ=2582` is 18 characters. It must never be trimmed to make room."""
    pages = ["X" * 9000, "t3.2 L曲げ ℓ=2582"]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    assert out[1] == "t3.2 L曲げ ℓ=2582", out[1]


def test_the_surplus_is_donated_not_wasted() -> None:
    """A page under its share hands the remainder to the page over it, so the budget
    is spent rather than reserved for text that does not exist."""
    pages = ["Z" * 9000, "tiny"]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    assert len(out[0]) > PAGE_TEXT_CAP // 2, len(out[0])


def test_the_budget_is_respected() -> None:
    pages = ["Q" * 9000 for _ in range(5)]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    assert sum(len(t) for t in out) <= PAGE_TEXT_CAP, sum(len(t) for t in out)


def test_the_share_is_even_when_every_page_is_long() -> None:
    pages = ["Q" * 9000 for _ in range(4)]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    lengths = {len(t) for t in out}
    assert max(lengths) - min(lengths) <= 1, lengths


def test_an_empty_document_is_not_a_crash() -> None:
    assert _fair_share([], PAGE_TEXT_CAP) == []


def test_many_pages_still_each_get_room() -> None:
    """Twelve pages against 4000 characters: thin, but nobody is cut out."""
    pages = ["P" * 2000 for _ in range(12)]
    out = _fair_share(pages, PAGE_TEXT_CAP)
    assert all(len(t) > 0 for t in out), [len(t) for t in out]
    assert sum(len(t) for t in out) <= PAGE_TEXT_CAP
