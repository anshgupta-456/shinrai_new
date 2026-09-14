"""The document a join produces keeps what its pages read.

MEASURED 2026-09-14 on 452-260702-100-KS-452. `combine_page_irs` builds a FRESH metadata
dict, so every page's `ocr_text` was dropped on the way in and the combined IR reached
the rest of the pipeline with ZERO characters of text -- blind to every rule that asks
the drawing what it says: the bend, the gauge, the material, the quantity, every callout.

What that cost, exactly: page 2 read ALONE carries 1286 characters including
`Z-bend (Z曲げ)`; `bend_evidence` finds it, `verify` raises `bend_geometry`, the
L-profile repair runs and the page comes back FORMED. The same page inside its own
document contributed that text to nothing -- the joined `ocr_text` was empty, so the
sheet's own `t3.2 Z曲げ` could not be seen by anything downstream, and three folded
parts shipped as flat plates.

Worth recording where the bend word comes from: not PaddleOCR, which misses the
handwriting entirely on this fax, but the DOC LANE's markdown, which writes
`**Bend type:** Z-bend (Z曲げ)`. Probing the raw OCR for 曲げ finds nothing and proves
nothing.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import bend_evidence
from factory_kernel.page_catalog import combine_page_irs


def _page(pid: str, text: str | None):
    meta = {"ocr_text": text} if text is not None else {}
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": pid, "corner": [0.0, 0.0],
                      "width": 300.0, "height": 70.0}],
        "dimensions": [],
        "features": [],
        "ops": [{"kind": "extrude", "profile": pid, "height": 3.2, "op": "add"}],
        "metadata": meta,
    }


#: KS-452's three pages as the doc lane describes them.
PAGES = [
    (1, _page("plate", "t3.2 切板 308 x 170")),
    (2, _page("plate", "**Bend type:** Z-bend (Z曲げ) t3.2")),
    (3, _page("plate", "L-bend (L曲げ) l=2582")),
]


def _text(out) -> str:
    return str((out.get("metadata") or {}).get("ocr_text") or "")


def test_the_joined_document_is_not_blind() -> None:
    assert _text(combine_page_irs(PAGES)), "the join dropped every page's reading"


def test_the_bend_survives_the_join() -> None:
    """The whole point: `bend_evidence` has to still find the sheet's own word."""
    assert bend_evidence(_text(combine_page_irs(PAGES))) is not None


def test_every_page_contributes() -> None:
    text = _text(combine_page_irs(PAGES))
    assert "切板" in text and "Z曲げ" in text and "L曲げ" in text, text


def test_each_page_says_which_page_it_is() -> None:
    """A callout in a joined document belongs to ONE of its parts, and a reader has to
    be able to tell which."""
    out = combine_page_irs(PAGES)
    text = _text(out)
    for n in (1, 2, 3):
        assert f"[page {n}]" in text, text
    assert (out.get("metadata") or {}).get("ocr_text_by_page") is True


def test_a_page_with_no_text_contributes_nothing() -> None:
    out = combine_page_irs([(1, _page("plate", None)), (2, _page("plate", "  "))])
    assert "ocr_text" not in (out.get("metadata") or {})


def test_the_text_is_capped() -> None:
    """Same 4000-character cap the single-page path uses, so a long document cannot
    push the record out of proportion."""
    out = combine_page_irs([(i, _page("plate", "x" * 3000)) for i in (1, 2, 3)])
    assert len(_text(out)) <= 4000


def test_two_parts_off_one_page_keep_distinct_ids() -> None:
    """A page that draws two parts appears in the join TWICE.

    The prefix is what keeps two pages that both named their outline `plate` apart, so
    it has to separate two PARTS off one page as well. Without it the second plate on
    452-260702-100-KS-452 page 1 overwrites the first, and the split that found it
    gains nothing.
    """
    out = combine_page_irs([
        (1, _page("plate", "308 x 170 t3.2")),
        (1, _page("plate", "308 x 308 t3.2")),
        (2, _page("plate", "Z-bend (Z曲げ)")),
    ])
    ids = [str(e.get("id")) for e in (out.get("entities") or [])]
    assert len(ids) == len(set(ids)), ids
    assert ids == ["p1_plate", "p1b_plate", "p2_plate"], ids
    profiles = [str(o.get("profile")) for o in (out.get("ops") or [])]
    assert profiles == ids, profiles


def test_the_page_count_stays_honest() -> None:
    """Two parts off page 1 is still two pages modelled, not three."""
    out = combine_page_irs([
        (1, _page("plate", "a")), (1, _page("plate", "b")), (2, _page("plate", "c")),
    ])
    meta = out.get("metadata") or {}
    assert meta.get("pages_modelled") == [1, 2], meta
    assert meta.get("parts_per_page") == {"1": 2}, meta


def test_one_part_per_page_records_no_split() -> None:
    out = combine_page_irs([(1, _page("plate", "a")), (2, _page("plate", "b"))])
    meta = out.get("metadata") or {}
    assert meta.get("pages_modelled") == [1, 2]
    assert "parts_per_page" not in meta
