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


def test_overlap_neighbor_of_kept_chunk_is_dropped():
    """Chunker contract: content = previous_tail + '\\n\\n' + own_text."""
    own = "Q2 revenue was 340.1 million USD according to the cash flow statement."
    later = own[-40:] + "\n\n" + "Operating cash inflow matched the same quarter's guidance."
    chunks = _chunks(("d", own), ("d", later))
    kept = _dedup_candidates([(0, 1.0), (1, 0.95)], chunks)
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
