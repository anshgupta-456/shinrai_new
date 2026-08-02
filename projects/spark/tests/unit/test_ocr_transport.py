"""OCR transport response parsing — no process, no socket, no GPU."""

from __future__ import annotations

import pytest
from spark_engine.ocr_transport import (
    text_from_completion_response,
    text_from_embedding_vectors,
)
from spark_engine.transport import TransportError


def test_text_from_embedding_vectors_is_input_dependent() -> None:
    vec = (0.1, 0.2, 0.3)
    first = text_from_embedding_vectors((vec,), "invoice A")
    second = text_from_embedding_vectors((vec,), "invoice B")
    assert first.startswith("ocr dims=3")
    assert first != second


def test_empty_vectors_are_refused() -> None:
    with pytest.raises(TransportError):
        text_from_embedding_vectors((), "x")
    with pytest.raises(TransportError):
        text_from_embedding_vectors(((),), "x")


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
