"""S3-M7 — decoding an embeddings response. Pure functions, no process, no socket, no GPU."""

from __future__ import annotations

import pytest
from spark_engine.embedding_transport import vectors_from_response
from spark_engine.transport import TransportError


def test_the_openai_envelope_is_decoded() -> None:
    body = {"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]}

    assert vectors_from_response(body) == ((0.1, 0.2, 0.3),)


def test_a_bare_embedding_is_decoded() -> None:
    """Some servers return this shape for a single input."""
    assert vectors_from_response({"embedding": [1.0, 2.0]}) == ((1.0, 2.0),)


def test_vectors_are_ordered_by_the_servers_own_index() -> None:
    """**A batching caller relies on position.**

    Returning vectors in arrival order would silently attach the wrong vector to the wrong text —
    a corruption with no symptom until someone searches and gets nonsense back.
    """
    body = {
        "data": [
            {"index": 2, "embedding": [3.0]},
            {"index": 0, "embedding": [1.0]},
            {"index": 1, "embedding": [2.0]},
        ]
    }

    assert vectors_from_response(body) == ((1.0,), (2.0,), (3.0,))


def test_integers_are_accepted_as_floats() -> None:
    """JSON has one number type; a server emitting `0` rather than `0.0` is not malformed."""
    assert vectors_from_response({"embedding": [1, 2]}) == ((1.0, 2.0),)


@pytest.mark.parametrize(
    "body",
    [
        "not an object",
        {"data": "not a list"},
        {"data": ["not an object"]},
        {"embedding": []},
        {"embedding": ["not a number"]},
        {"nothing": "useful"},
    ],
)
def test_a_malformed_body_raises_rather_than_returning_what_it_could_parse(body: object) -> None:
    """**Half a batch is worse than none: the caller cannot tell which half.**"""
    with pytest.raises(TransportError):
        vectors_from_response(body)
