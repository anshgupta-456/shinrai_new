"""The whole text is kept, and the doc lane stays distinguishable from the OCR in it.

Audit 2026-09-24:

* A5 -- `metadata.ocr_text` is capped at 4000 characters and the doc lane's markdown comes
  first in it, while the commit-point verify (the one readiness consults) read it back
  truncated. The full text now rides beside it as `ocr_text_full`.
* K3 -- the number readers mine one joined string in which the Qwen doc lane's markdown
  and PaddleOCR's chunks are indistinguishable. The record now keeps them apart.
"""
from __future__ import annotations

from factory_kernel.merge import merge_sketch_ir, stamp_ocr_text


def test_short_text_has_no_second_copy() -> None:
    meta: dict = {"ocr_text_full": "stale"}
    stamp_ocr_text(meta, "4-φ9\nt3.2\n")
    assert meta["ocr_text"] == "4-φ9\nt3.2\n"
    assert "ocr_text_full" not in meta


def test_long_text_keeps_its_tail() -> None:
    text = "x" * 5000 + "\n6-φ13\n"
    meta: dict = {}
    stamp_ocr_text(meta, text)
    assert len(meta["ocr_text"]) == 4000
    assert meta["ocr_text_full"].endswith("6-φ13\n")


def _vision() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 200.0}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    }


def test_the_doc_lane_and_the_ocr_are_recorded_apart() -> None:
    payload = {
        "chunks": [
            {"text": "**Overall Width:** 300 mm\n**Overall Height:** 200 mm\n", "source": "pixelrag"},
            {"content": "4-φ9 t3.2"},
        ],
        "metadata": {"doc_markdown_lane": "pixelrag"},
    }
    meta = merge_sketch_ir(_vision(), payload)["metadata"]
    assert meta["ocr_only_text"] == "4-φ9 t3.2"
    assert meta["text_sources"]["doc_lane"] == "pixelrag"
    assert meta["text_sources"]["ocr_chars"] == len("4-φ9 t3.2")
    assert meta["text_sources"]["doc_lane_chars"] > 0
    assert meta["extent_label_source"] == "doc_lane"


def test_a_label_the_ocr_also_read_is_not_attributed_to_the_doc_lane() -> None:
    payload = {
        "chunks": [
            {"text": "**Overall Width:** 300 mm\n**Overall Height:** 200 mm\n", "source": "pixelrag"},
            {"content": "Overall Width: 300\nOverall Height: 200\n"},
        ],
        "metadata": {"doc_markdown_lane": "pixelrag"},
    }
    meta = merge_sketch_ir(_vision(), payload)["metadata"]
    assert "extent_label_source" not in meta


def test_no_doc_lane_means_no_split_copy() -> None:
    meta = merge_sketch_ir(_vision(), {"chunks": [{"content": "4-φ9 t3.2"}]})["metadata"]
    assert "ocr_only_text" not in meta
    assert meta["text_sources"] == {"ocr_chars": len("4-φ9 t3.2"), "doc_lane_chars": 0, "doc_lane": None}
