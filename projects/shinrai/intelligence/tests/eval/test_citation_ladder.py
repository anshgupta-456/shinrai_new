"""Citation ladder tests (P4-M9)."""

from __future__ import annotations

from sil.response.citation_ladder import verify_citations


def test_verify_ok_with_page_and_bbox() -> None:
    v = verify_citations(
        "Answer [1]",
        {1: {"text": "src"}},
        {1: {"page": 1, "bbox": [0, 0, 1, 1]}},
    )
    assert v.ok is True


def test_verify_missing_index() -> None:
    v = verify_citations(
        "Answer [2]",
        {1: {"text": "src"}},
        {1: {"page": 1}},
    )
    assert v.ok is False
    assert v.missing_indices == (2,)


def test_verify_incomplete_sidecar() -> None:
    v = verify_citations(
        "Answer [1]",
        {1: {"text": "src"}},
        {1: {"note": "no page or bbox"}},
    )
    assert v.ok is False
    assert v.incomplete_sidecar == (1,)
