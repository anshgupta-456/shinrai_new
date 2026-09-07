"""Per-page text must come from the regions, or two pages always look identical.

MEASURED 2026-09-07: `_page_texts_from_ocr` splits on `<PAGE>` markers and, when there are
none, hands the WHOLE document back once per page. The direct-OCR rescue path emits no
markers, so easy_drawing_1 reached the page check with both pages holding the same text —
identical texts always agree, and a six-part quotation never split. The regions do carry a
page number, and the container's own log says so: "direct OCR rescue: 716 chars, 134
regions (2 page(s))".
"""
from __future__ import annotations

import sys
from pathlib import Path

_VISION = Path(__file__).resolve().parents[1]
if str(_VISION) not in sys.path:
    sys.path.insert(0, str(_VISION))

from factory_pipeline import _page_texts, _page_texts_from_ocr


def _payload(pages: dict[int, list[str]]) -> dict:
    return {"regions": [
        {"id": f"r{p}_{i}", "page": p, "text": t, "bbox": [0, 0, 1, 1]}
        for p, texts in pages.items() for i, t in enumerate(texts)
    ]}


def test_regions_split_the_document_by_page() -> None:
    out = _page_texts(_payload({1: ["80", "t8"], 2: ["72", "54"]}), "80 t8 72 54", 2)
    assert out == ["80 t8", "72 54"]


def test_the_marker_split_is_the_fallback() -> None:
    out = _page_texts({"regions": []}, "front <PAGE> section", 2)
    assert out == ["front", "section"]


def test_one_page_of_regions_does_not_masquerade_as_a_split() -> None:
    """All regions on page 1 is not evidence about page 2; fall back rather than invent
    an empty second page."""
    out = _page_texts(_payload({1: ["80", "t8"]}), "80 t8", 2)
    assert out == _page_texts_from_ocr("80 t8", 2)


def test_a_page_with_no_regions_comes_back_empty_not_duplicated() -> None:
    out = _page_texts(_payload({1: ["80"], 2: ["72"], 3: []}), "80 72", 3)
    assert out == ["80", "72", ""]
