"""The pure-function parts of SubprocessRerankTransport.

As with embedding, every decision the transport makes without needing a socket is pushed
here so it can be verified without a GPU.
"""

from __future__ import annotations

import json

import pytest
from spark_engine.rerank_transport import scores_from_response
from spark_engine.transport import TransportError

# -- the parser -----------------------------------------------------------------------------


def test_a_well_formed_response_becomes_ordered_scores() -> None:
    """The server returns `{"results": [{"index": N, "relevance_score": F}]}`.

    The transport MUST sort by `index` so the scores match the original passage order,
    rather than sorting by score. Ranking is a presentation concern.
    """
    payload = json.dumps(
        {
            "results": [
                {"index": 2, "relevance_score": 0.1},
                {"index": 0, "relevance_score": 0.9},
                {"index": 1, "relevance_score": 0.5},
            ]
        }
    )

    scores = scores_from_response(payload, expected_count=3)

    assert len(scores) == 3
    assert scores[0].score == 0.9  # index 0
    assert scores[1].score == 0.5  # index 1
    assert scores[2].score == 0.1  # index 2


def test_a_missing_result_is_a_transport_error() -> None:
    """If the server scores fewer passages than requested, the result is malformed."""
    payload = json.dumps(
        {
            "results": [
                {"index": 0, "relevance_score": 0.9},
            ]
        }
    )

    with pytest.raises(TransportError, match="engine returned 1 scores for 2 passages"):
        scores_from_response(payload, expected_count=2)


def test_a_missing_index_is_refused() -> None:
    """Without an index, the scores cannot be aligned with the passages."""
    payload = json.dumps(
        {
            "results": [
                {"relevance_score": 0.9},
            ]
        }
    )

    with pytest.raises(TransportError, match="missing integer 'index'"):
        scores_from_response(payload, expected_count=1)


def test_a_missing_relevance_score_is_refused() -> None:
    payload = json.dumps(
        {
            "results": [
                {"index": 0},
            ]
        }
    )

    with pytest.raises(TransportError, match="missing numeric 'relevance_score'"):
        scores_from_response(payload, expected_count=1)


def test_non_json_is_a_transport_error() -> None:
    with pytest.raises(TransportError, match="unreadable rerank response"):
        scores_from_response("Not JSON", expected_count=1)


def test_missing_results_key_is_a_transport_error() -> None:
    payload = json.dumps({"scores": []})
    with pytest.raises(TransportError, match="'results' is not a list"):
        scores_from_response(payload, expected_count=0)
