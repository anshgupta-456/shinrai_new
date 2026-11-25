"""Duplicate suppression must catch the duplicates the pipeline actually creates.

Exact whitespace-normalized equality never fires on 200-char overlap neighbors
(audit B4, measured dup_ratio ≈ 0.004). Near-dup Jaccard + overlap-prefix
detection + a per-document cap recover the wasted top_k slots.
"""
from __future__ import annotations

from types import SimpleNamespace

from shinrai_gbrain.server import _cap_per_document, _dedup_candidates


def _chunks(*rows: tuple[str, str]) -> dict[int, SimpleNamespace]:
    """rid → chunk-like object with content + document_id."""
    return {
        i: SimpleNamespace(content=content, document_id=doc)
        for i, (doc, content) in enumerate(rows)
    }


def test_exact_duplicate_still_dropped():
    dup = "gamma: まったく同じ内容の重複チャンクです。"
    chunks = _chunks(("d", dup), ("d", dup), ("d", "delta: 異なる内容。"))
    kept = _dedup_candidates([(0, 1.0), (1, 0.9), (2, 0.8)], chunks)
    assert [rid for rid, _ in kept] == [0, 2]


def test_exact_duplicate_across_documents_is_kept():
    """Re-ingest mints a new file_id; the leftover index row has the same
    OCR bytes. Collapsing those hid the live document (handwritten Notes-16
    hit@5=0 while the answer was copied from the orphan chunk)."""
    body = "increment ++ increases the operand by 1. bitwise and or xor complement."
    chunks = _chunks(("file_old", body), ("file_new", body))
    kept = _dedup_candidates([(0, 1.8), (1, 1.7)], chunks)
    assert [rid for rid, _ in kept] == [0, 1]


def _chunk(doc: str, own: str, start: int, prefix: str = "", primary: str | None = None) -> SimpleNamespace:
    """A chunk as the store returns it. Chunker contract: content = previous_tail + '\\n\\n' + own_text, and the
    char span covers the OWN text only."""
    content = f"{prefix}\n\n{own}" if prefix else own
    return SimpleNamespace(
        content=content, document_id=doc, char_start=start, char_end=start + len(own), primary_content=primary,
    )


def test_overlap_neighbor_with_its_own_text_is_kept():
    """The next chunk repeats the previous chunk's last 200 characters and then says something new. It is not a
    duplicate: dropping it removed the answer (EnronQA, 2026-11-06: the "$66" prize chunk ranked #1 by the reranker
    and never reached the model, because it began with the tail of a chunk already kept)."""
    first = "Q2 revenue was 340.1 million USD according to the cash flow statement."
    second = "Operating cash inflow matched the same quarter's guidance."
    chunks = {
        0: _chunk("d", first, 0),
        1: _chunk("d", second, len(first) + 2, prefix=first[-40:]),
    }
    kept = _dedup_candidates([(0, 1.0), (1, 0.95)], chunks)
    assert [rid for rid, _ in kept] == [0, 1]


def test_overlap_neighbor_is_kept_when_spans_are_unknown():
    """A row without usable span data (pre-migration) is compared whole; sharing a tail still makes no duplicate."""
    first = "Q2 revenue was 340.1 million USD according to the cash flow statement."
    second = first[-40:] + "\n\n" + "Operating cash inflow matched the same quarter's guidance."
    chunks = {
        0: SimpleNamespace(content=first, document_id="d", char_start=0, char_end=0, primary_content=None),
        1: SimpleNamespace(content=second, document_id="d", char_start=0, char_end=0, primary_content=None),
    }
    kept = _dedup_candidates([(0, 1.0), (1, 0.95)], chunks)
    assert [rid for rid, _ in kept] == [0, 1]


def test_previous_chunk_of_a_kept_chunk_is_kept():
    """The other direction: a chunk whose tail opens a chunk already kept still has text the kept one does not show
    (the grounding layer cites the OWN span, without the overlap prefix)."""
    first = "Developers of distributed generation that is 50 MWs or greater must receive certification."
    second = "Barrier: excessive and unnecessary utility stand-by charges."
    chunks = {
        0: _chunk("d", second, len(first) + 2, prefix=first[-60:]),
        1: _chunk("d", first, 0),
    }
    kept = _dedup_candidates([(0, 1.0), (1, 0.9)], chunks)
    assert [rid for rid, _ in kept] == [0, 1]


def test_same_own_text_behind_a_different_overlap_is_dropped():
    """Duplicates are judged on what is shown: the same paragraph twice in one document (a quoted reply repeating
    the original) is one excerpt, whatever overlap each copy happens to start with."""
    para = "Please confirm the delivery schedule for the Moon Palace booking by Friday."
    chunks = {
        0: _chunk("d", para, 100, prefix="earlier text of the first message, long enough to differ"),
        1: _chunk("d", para, 900, prefix="a different tail from the quoted reply further down here"),
    }
    kept = _dedup_candidates([(0, 1.0), (1, 0.9)], chunks)
    assert [rid for rid, _ in kept] == [0]


def test_primary_content_is_the_text_compared():
    """When the store holds the clean cited span, that is the chunk's text for duplicate checks."""
    para = "Headcount at period end was 6,351 employees across all regions."
    chunks = {
        0: _chunk("d", para, 0, primary=para),
        1: SimpleNamespace(content="unrelated overlap words here\n\n" + para, document_id="d",
                           char_start=0, char_end=0, primary_content=para),
    }
    kept = _dedup_candidates([(0, 1.0), (1, 0.9)], chunks)
    assert [rid for rid, _ in kept] == [0]


def test_high_jaccard_near_duplicate_is_dropped():
    a = "alpha bravo charlie delta echo foxtrot golf hotel india"
    b = "alpha bravo charlie delta echo foxtrot golf hotel india extra"
    chunks = _chunks(("d", a), ("d", b))
    kept = _dedup_candidates([(0, 1.0), (1, 0.99)], chunks)
    assert [rid for rid, _ in kept] == [0]


def test_distinct_prose_from_same_doc_is_kept():
    chunks = _chunks(
        ("d", "Cash from operations was 340.1 million."),
        ("d", "Headcount at period end was 6,351 employees."),
    )
    kept = _dedup_candidates([(0, 1.0), (1, 0.9)], chunks)
    assert [rid for rid, _ in kept] == [0, 1]


def test_per_document_cap_keeps_highest_ranked_then_other_docs():
    chunks = _chunks(
        ("d1", "alpha one unique revenue figure 111"),
        ("d1", "bravo two unique headcount figure 222"),
        ("d1", "charlie three unique ratio figure 333"),
        ("d1", "delta four unique margin figure 444"),
        ("d2", "echo other company cash 555"),
    )
    ordered = [(i, 1.0 - i * 0.01) for i in range(5)]
    capped = _cap_per_document(ordered, chunks, cap=3)
    docs = [chunks[rid].document_id for rid, _ in capped]
    assert docs.count("d1") == 3
    assert "d2" in docs
    assert [rid for rid, _ in capped][:3] == [0, 1, 2]
