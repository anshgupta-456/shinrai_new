"""Hybrid OCR fallback when vision fails."""
from __future__ import annotations

from extract_hybrid import _fallback_clarify_stub


def test_clarify_stub_when_vision_failed():
    payload = {"chunks": [{"content": "Hohlwelle 120 mm 80 mm φ10 t=15"}]}
    ir = _fallback_clarify_stub(payload, ["vision_parse_failed: empty"])
    assert ir is not None
    assert ir["clarify"]
    assert ir["entities"][0]["width"] == 120


def test_clarify_stub_with_no_ocr_text_still_reviews_on_vision_fail():
    ir = _fallback_clarify_stub({"chunks": []}, ["vision_parse_failed: empty"])
    assert ir is not None
    assert ir["clarify"][0]["code"] == "complex_drawing"


def test_clarify_stub_with_no_signal():
    assert _fallback_clarify_stub({"chunks": []}, []) is None
