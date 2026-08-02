"""OCR transport response parsing — no process, no socket, no GPU."""

from __future__ import annotations

import pytest
from spark_engine.ocr_transport import text_from_completion_response
from spark_engine.transport import TransportError


def test_text_from_completion_response_reads_the_first_choice() -> None:
    assert (
        text_from_completion_response({"choices": [{"text": "hello world", "index": 0}]})
        == "hello world"
    )


def test_malformed_bodies_are_refused() -> None:
    with pytest.raises(TransportError):
        text_from_completion_response("not an object")
    with pytest.raises(TransportError):
        text_from_completion_response({})
    with pytest.raises(TransportError):
        text_from_completion_response({"choices": []})
    with pytest.raises(TransportError):
        text_from_completion_response({"choices": [{"index": 0}]})
