"""corpus identity (W0.1): the three properties that decide whether
answer-accuracy is measurable at all.

The 2026-07-24 run scored answer_accuracy 31.3% against a corpus whose
information-theoretic ceiling was ~20%, because:

  (a) (company, FY, quarter) was NOT unique — 20 companies x 100 documents with
      fy = 2022 + (doc_idx % 4), and 20 % 4 == 0, so every recurrence of a
      company shared its period. Five documents answered every question.
  (b) only the cover page named the company, so every chunk holding a number was
      lexically anonymous.
  (c) body slots re-rendered 2-3x per document from an advancing rng, so one
      document stated three different values for the same section.

These tests fail if any of that regresses. See docs/CORPORATE-RAG-V2-PIPELINE.md
§W0.1 and docs/evaluation/RAG-GAP-AUDIT-2026-08-13.md §A1-A3.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from make_scanned_pdfs import (
    _COMPANIES,
    _QUARTERS,
    _REPORT_KINDS,
    CorpIdentity,
    _corp_identity,
    assert_identity_unique,
)
from make_text_reports import _PAGE_SEP, build_report_txt

# The configured corpus size; the property must hold well past it.
N_DOCS = 100
PAGES = 25


# ── (a) identity is unique ───────────────────────────────────────────────────
@pytest.mark.parametrize("n", [20, 100, 500, 2000])
def test_identity_key_unique_at_any_corpus_size(n: int) -> None:
    assert_identity_unique(n)


def test_identity_keys_are_all_distinct() -> None:
    keys = {_corp_identity(d).key for d in range(N_DOCS)}
    assert len(keys) == N_DOCS


def test_repeated_company_gets_a_different_period() -> None:
    """The audit's worked example: Adventure Works Global at doc_idx
    {3, 23, 43, 63, 83} was five documents all stamped Q4 FY2025."""
    idxs = [d for d in range(N_DOCS) if _corp_identity(d).company == "Adventure Works Global"]
    assert len(idxs) == 5, "expected the company to recur 5x in a 100-doc corpus"
    periods = [(_corp_identity(d).fy, _corp_identity(d).quarter) for d in idxs]
    assert len(set(periods)) == len(periods), f"periods collide: {periods}"


def test_the_old_broken_derivation_would_be_caught() -> None:
    """Mutation proof: a test that cannot fail is not a test."""
    def broken(doc_idx: int) -> CorpIdentity:
        return CorpIdentity(
            doc_idx=doc_idx,
            company=_COMPANIES[doc_idx % len(_COMPANIES)],
            report_kind=_REPORT_KINDS[doc_idx % len(_REPORT_KINDS)],
            fy=2022 + (doc_idx % 4),          # the pre-W0.1 derivation
            quarter=_QUARTERS[doc_idx % 4],
        )

    import make_scanned_pdfs as m

    original = m._corp_identity
    m._corp_identity = broken
    try:
        with pytest.raises(AssertionError, match="identity collision"):
            m.assert_identity_unique(N_DOCS)
    finally:
        m._corp_identity = original


def test_identity_line_is_ocr_safe_ascii() -> None:
    """The running header is the retrieval anchor on every page and must survive
    OCR — em dashes and middots do not."""
    for d in range(N_DOCS):
        line = _corp_identity(d).line
        assert "—" not in line and "·" not in line, line
        assert str(_corp_identity(d).fy) in line
        assert _corp_identity(d).quarter in line


# ── (b) + (c) the rendered document ──────────────────────────────────────────
@pytest.fixture(scope="module")
def sample_docs(tmp_path_factory) -> dict[int, list[str]]:
    """A few documents spanning several company recurrences, split into pages."""
    out = tmp_path_factory.mktemp("text_reports")
    docs: dict[int, list[str]] = {}
    for d in (0, 3, 23, 63, 99):
        p = out / f"text_report_{d:03d}.txt"
        build_report_txt(d, PAGES, p)
        docs[d] = p.read_text(encoding="utf-8").split(_PAGE_SEP)
    return docs


def test_every_page_carries_the_company(sample_docs) -> None:
    for d, pages in sample_docs.items():
        company = _corp_identity(d).company
        missing = [n for n, pg in enumerate(pages, 1) if company not in pg]
        assert not missing, f"doc {d}: company absent from pages {missing}"


def test_every_body_page_carries_the_full_identity(sample_docs) -> None:
    for d, pages in sample_docs.items():
        line = _corp_identity(d).line
        for n, pg in enumerate(pages[2:], start=3):
            assert line in pg, f"doc {d} page {n} missing identity header"


def test_a_slot_never_renders_twice_with_different_numbers(sample_docs) -> None:
    for d, pages in sample_docs.items():
        by_slot: dict[int, set[str]] = {}
        for i, pg in enumerate(pages[2:]):
            by_slot.setdefault(i % 10, set()).add(pg)
        contradictory = sorted(s for s, v in by_slot.items() if len(v) > 1)
        assert not contradictory, f"doc {d}: slots {contradictory} contradict themselves"


def test_document_has_the_expected_page_count(sample_docs) -> None:
    for d, pages in sample_docs.items():
        assert len(pages) == PAGES, f"doc {d}: {len(pages)} pages, expected {PAGES}"
