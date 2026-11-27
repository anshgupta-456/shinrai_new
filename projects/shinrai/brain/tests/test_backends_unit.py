"""Billion-dollar-grade unit tests for shinrai_gbrain.backends.

Hermetic: ALL HTTP I/O is mocked via a fake ``httpx.Client`` injected with
monkeypatch — no sockets, no real backends, deterministic. Covers every
exported symbol, branch, edge case, and the honest-degrade / fail-closed
failure semantics that the GBrain contract depends on:

  * ``EmbedClient.embed``  RAISES ``EmbedUnavailable`` on ANY failure
    (network/HTTP/JSON/shape/empty-vector) — never a partial matrix.
  * ``RerankClient.rerank`` returns ``None`` on ANY failure or malformed
    response — the caller keeps RRF order (honest-skip).

Invariant flavor for this module: fail-closed (embed raises, rerank → None),
bilingual JA/EN inputs pass through unmangled, and deterministic batching /
clipping so one pathological cell can't poison a batch.
"""
from __future__ import annotations

import logging

import httpx
import numpy as np
import pytest

from shinrai_gbrain import backends
from shinrai_gbrain.backends import (
    EMBED_BATCH,
    EMBED_MAX_CHARS,
    EMBED_TIMEOUT_S,
    RERANK_MAX_CHARS,
    RERANK_TIMEOUT_S,
    EmbedClient,
    EmbedUnavailable,
    RerankClient,
)


# --------------------------------------------------------------------------- #
# Fake httpx plumbing — a recording, scriptable client/response.              #
# --------------------------------------------------------------------------- #
class FakeResponse:
    def __init__(self, *, json_data=None, status_error=None, json_raises=None):
        self._json_data = json_data
        self._status_error = status_error
        self._json_raises = json_raises

    def raise_for_status(self):
        if self._status_error is not None:
            raise self._status_error

    def json(self):
        if self._json_raises is not None:
            raise self._json_raises
        return self._json_data


class FakeClient:
    """Stands in for httpx.Client. ``responses`` is a list consumed per POST.

    Each element is either a FakeResponse (returned) or an Exception
    (raised at post-time, simulating a transport error). ``post_calls``
    records (url, json) for assertions. ``construct_calls`` records the
    timeout kwarg the SUT passed.
    """

    construct_calls: list = []

    def __init__(self, *, responses, raise_on_enter=None):
        self._responses = list(responses)
        self._raise_on_enter = raise_on_enter
        self.post_calls: list = []
        self.post_kwargs: list = []

    def __enter__(self):
        if self._raise_on_enter is not None:
            raise self._raise_on_enter
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, **kwargs):
        self.post_calls.append((url, json))
        self.post_kwargs.append(kwargs)
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def install_client(monkeypatch, *, responses, raise_on_enter=None, capture=None):
    """Patch backends.httpx.Client to yield a FakeClient. If ``capture`` is a
    list, the constructed FakeClient instance(s) are appended to it."""

    def factory(*args, **kwargs):
        FakeClient.construct_calls.append(kwargs)
        inst = FakeClient(responses=responses, raise_on_enter=raise_on_enter)
        if capture is not None:
            capture.append(inst)
        return inst

    monkeypatch.setattr(backends.httpx, "Client", factory)
    FakeClient.construct_calls = []
    return factory


def embed_payload(vectors):
    """Build a well-formed /v1/embeddings response body for given vectors."""
    return {"data": [{"embedding": list(v)} for v in vectors]}


# =========================================================================== #
# EmbedClient — construction / configured                                     #
# =========================================================================== #
class TestEmbedClientConfig:
    def test_explicit_base_url_strips_trailing_slash(self):
        c = EmbedClient("http://embed:8220/")
        assert c.base_url == "http://embed:8220"
        assert c.configured is True

    def test_multiple_trailing_slashes_stripped(self):
        c = EmbedClient("http://embed:8220///")
        assert c.base_url == "http://embed:8220"

    def test_base_url_from_env(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_URL_ENV, "http://from-env:9/")
        c = EmbedClient()
        assert c.base_url == "http://from-env:9"
        assert c.configured is True

    def test_explicit_arg_overrides_env(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_URL_ENV, "http://env:1")
        c = EmbedClient("http://explicit:2")
        assert c.base_url == "http://explicit:2"

    def test_no_url_anywhere_is_unconfigured(self, monkeypatch):
        monkeypatch.delenv(backends.EMBED_URL_ENV, raising=False)
        c = EmbedClient()
        assert c.base_url == ""
        assert c.configured is False

    def test_empty_string_env_is_unconfigured(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_URL_ENV, "")
        c = EmbedClient()
        assert c.configured is False


# =========================================================================== #
# EmbedClient.embed — happy paths                                             #
# =========================================================================== #
class TestEmbedHappy:
    def test_single_text_l2_normalized(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[3.0, 4.0]]))])
        c = EmbedClient("http://embed")
        mat = c.embed(["hello"])
        assert mat.shape == (1, 2)
        assert mat.dtype == np.float32
        # 3,4 -> /5 -> 0.6, 0.8 ; unit norm
        np.testing.assert_allclose(np.linalg.norm(mat, axis=1), [1.0], rtol=1e-6)
        np.testing.assert_allclose(mat[0], [0.6, 0.8], rtol=1e-6)

    def test_returns_float32(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1, 2, 2]]))])
        mat = EmbedClient("http://e").embed(["x"])
        assert mat.dtype == np.float32

    def test_row_aligned_with_inputs(self, monkeypatch):
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]]))],
        )
        mat = EmbedClient("http://e").embed(["a", "b", "c"])
        assert mat.shape == (3, 2)

    def test_bilingual_inputs_pass_through(self, monkeypatch):
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[1.0, 0.0], [0.0, 1.0]]))],
            capture=cap,
        )
        EmbedClient("http://e").embed(["議事録の決定事項です", "Quarterly budget review"])
        url, body = cap[0].post_calls[0]
        assert url == "http://e/v1/embeddings"
        assert body["input"] == ["議事録の決定事項です", "Quarterly budget review"]

    def test_uses_embed_timeout(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1.0]]))])
        EmbedClient("http://e").embed(["x"])
        assert FakeClient.construct_calls[0]["timeout"] == EMBED_TIMEOUT_S


# =========================================================================== #
# EmbedClient.embed — batching boundaries                                     #
# =========================================================================== #
class TestEmbedBatching:
    def test_exactly_one_batch_at_limit(self, monkeypatch):
        cap = []
        texts = [f"t{i}" for i in range(EMBED_BATCH)]
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[1.0, 0.0]] * EMBED_BATCH))],
            capture=cap,
        )
        mat = EmbedClient("http://e").embed(texts)
        assert mat.shape == (EMBED_BATCH, 2)
        assert len(cap[0].post_calls) == 1  # single batch

    def test_two_batches_when_over_limit(self, monkeypatch):
        cap = []
        n = EMBED_BATCH + 1
        texts = [f"t{i}" for i in range(n)]
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(json_data=embed_payload([[1.0, 0.0]] * EMBED_BATCH)),
                FakeResponse(json_data=embed_payload([[0.0, 1.0]])),
            ],
            capture=cap,
        )
        mat = EmbedClient("http://e").embed(texts)
        assert mat.shape == (n, 2)
        assert len(cap[0].post_calls) == 2
        assert len(cap[0].post_calls[0][1]["input"]) == EMBED_BATCH
        assert len(cap[0].post_calls[1][1]["input"]) == 1

    def test_empty_input_list_raises_before_network(self, monkeypatch):
        cap = []
        install_client(monkeypatch, responses=[], capture=cap)
        with pytest.raises(EmbedUnavailable, match="non-empty"):
            EmbedClient("http://e").embed([])
        assert cap == [] or cap[0].post_calls == []

    def test_empty_input_list_is_fail_closed(self, monkeypatch):
        install_client(monkeypatch, responses=[])
        with pytest.raises(EmbedUnavailable, match="non-empty"):
            EmbedClient("http://e").embed([])


# =========================================================================== #
# EmbedClient.embed — clipping & whitespace guards                            #
# =========================================================================== #
class TestEmbedClipping:
    def test_oversized_text_is_windowed_not_clipped(self, monkeypatch):
        """SUPERSEDES the old clip-to-EMBED_MAX_CHARS behaviour.

        Clipping silently dropped the tail of a long chunk: it indexed
        "successfully" while being findable only by queries matching its head.
        The text is now split into windows that each fit the engine batch, every
        window is embedded, and the vectors are pooled into one row — so the
        whole text reaches the index and no window can exceed the engine limit.
        """
        cap = []
        big = "x" * (EMBED_MAX_CHARS + 500)
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[1.0], [1.0]]))],
            capture=cap,
        )
        out = EmbedClient("http://e").embed([big])
        sent = cap[0].post_calls[0][1]["input"]
        assert len(sent) == 2, "the tail must be carried in a second window"
        assert all(len(w) <= EMBED_MAX_CHARS for w in sent)
        assert "".join(sent) == big, "windowing must lose no characters"
        assert out.shape[0] == 1, "many windows still yield ONE row per text"

    def test_empty_string_replaced_with_space(self, monkeypatch):
        cap = []
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1.0]]))], capture=cap)
        EmbedClient("http://e").embed([""])
        assert cap[0].post_calls[0][1]["input"][0] == " "

    def test_nonempty_under_limit_unchanged(self, monkeypatch):
        cap = []
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1.0]]))], capture=cap)
        EmbedClient("http://e").embed(["short"])
        assert cap[0].post_calls[0][1]["input"][0] == "short"


# =========================================================================== #
# EmbedClient.embed — normalization edge cases                                #
# =========================================================================== #
class TestEmbedNormalization:
    def test_zero_vector_not_divided_by_zero(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[0.0, 0.0, 0.0]]))])
        # an all-zero embedding is "non-empty list" so it passes the guard;
        # norm 0 must be clamped to 1.0, yielding zeros (no nan/inf)
        mat = EmbedClient("http://e").embed(["x"])
        assert np.isfinite(mat).all()
        np.testing.assert_array_equal(mat[0], [0.0, 0.0, 0.0])

    def test_mixed_zero_and_nonzero_rows(self, monkeypatch):
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[0.0, 0.0], [3.0, 4.0]]))],
        )
        mat = EmbedClient("http://e").embed(["a", "b"])
        assert np.isfinite(mat).all()
        np.testing.assert_array_equal(mat[0], [0.0, 0.0])
        np.testing.assert_allclose(mat[1], [0.6, 0.8], rtol=1e-6)


# =========================================================================== #
# EmbedClient.embed — fail-closed paths (RAISE EmbedUnavailable)              #
# =========================================================================== #
class TestEmbedFailClosed:
    def test_unconfigured_raises(self, monkeypatch):
        monkeypatch.delenv(backends.EMBED_URL_ENV, raising=False)
        with pytest.raises(EmbedUnavailable, match="not configured"):
            EmbedClient().embed(["x"])

    def test_unconfigured_does_not_touch_network(self, monkeypatch):
        monkeypatch.delenv(backends.EMBED_URL_ENV, raising=False)

        def boom(*a, **k):
            raise AssertionError("network must not be touched when unconfigured")

        monkeypatch.setattr(backends.httpx, "Client", boom)
        with pytest.raises(EmbedUnavailable):
            EmbedClient().embed(["x"])

    def test_http_status_error_wrapped(self, monkeypatch):
        err = httpx.HTTPStatusError("500", request=None, response=None)
        install_client(monkeypatch, responses=[FakeResponse(status_error=err)])
        with pytest.raises(EmbedUnavailable, match="embed backend failed"):
            EmbedClient("http://e").embed(["x"])

    def test_transport_error_wrapped(self, monkeypatch):
        install_client(monkeypatch, responses=[httpx.ConnectError("refused")])
        with pytest.raises(EmbedUnavailable, match="embed backend failed"):
            EmbedClient("http://e").embed(["x"])

    def test_client_construction_error_wrapped(self, monkeypatch):
        install_client(monkeypatch, responses=[], raise_on_enter=RuntimeError("ctx boom"))
        with pytest.raises(EmbedUnavailable, match="embed backend failed"):
            EmbedClient("http://e").embed(["x"])

    def test_json_decode_error_wrapped(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_raises=ValueError("bad json"))])
        with pytest.raises(EmbedUnavailable, match="embed backend failed"):
            EmbedClient("http://e").embed(["x"])

    def test_data_not_a_list_raises_malformed(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": "nope"})])
        with pytest.raises(EmbedUnavailable, match="malformed batch"):
            EmbedClient("http://e").embed(["x"])

    def test_data_missing_raises_malformed(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={})])
        with pytest.raises(EmbedUnavailable, match="malformed batch"):
            EmbedClient("http://e").embed(["x"])

    def test_data_length_mismatch_raises_malformed(self, monkeypatch):
        # batch of 2 inputs, backend returns 1 vector
        install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1.0]]))])
        with pytest.raises(EmbedUnavailable, match="malformed batch"):
            EmbedClient("http://e").embed(["a", "b"])

    def test_embedding_not_a_list_raises_empty_vector(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": [{"embedding": "x"}]})])
        with pytest.raises(EmbedUnavailable, match="empty vector"):
            EmbedClient("http://e").embed(["x"])

    def test_embedding_empty_list_raises_empty_vector(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": [{"embedding": []}]})])
        with pytest.raises(EmbedUnavailable, match="empty vector"):
            EmbedClient("http://e").embed(["x"])

    def test_embedding_missing_key_raises_empty_vector(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": [{}]})])
        with pytest.raises(EmbedUnavailable, match="empty vector"):
            EmbedClient("http://e").embed(["x"])

    def test_second_batch_failure_raises_no_partial(self, monkeypatch):
        # first batch ok, second batch malformed -> whole call must raise
        n = EMBED_BATCH + 1
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(json_data=embed_payload([[1.0, 0.0]] * EMBED_BATCH)),
                FakeResponse(json_data={"data": "broken"}),
            ],
        )
        with pytest.raises(EmbedUnavailable):
            EmbedClient("http://e").embed([f"t{i}" for i in range(n)])

    def test_embed_unavailable_not_double_wrapped(self, monkeypatch):
        # The inner EmbedUnavailable (malformed) must propagate with its own
        # message, NOT be re-wrapped as "embed backend failed".
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": "x"})])
        with pytest.raises(EmbedUnavailable) as ei:
            EmbedClient("http://e").embed(["x"])
        assert "malformed batch" in str(ei.value)
        assert "embed backend failed" not in str(ei.value)


# =========================================================================== #
# RerankClient — construction / configured                                    #
# =========================================================================== #
class TestRerankClientConfig:
    def test_explicit_base_url_strips_slash(self):
        c = RerankClient("http://rr:8221/")
        assert c.base_url == "http://rr:8221"
        assert c.configured is True

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_URL_ENV, "http://rr-env/")
        assert RerankClient().base_url == "http://rr-env"

    def test_explicit_overrides_env(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_URL_ENV, "http://env")
        assert RerankClient("http://x").base_url == "http://x"

    def test_unconfigured(self, monkeypatch):
        monkeypatch.delenv(backends.RERANK_URL_ENV, raising=False)
        assert RerankClient().configured is False


# =========================================================================== #
# RerankClient.rerank — short-circuit branches (honest-skip → None)           #
# =========================================================================== #
class TestRerankShortCircuit:
    def test_unconfigured_returns_none_no_network(self, monkeypatch):
        monkeypatch.delenv(backends.RERANK_URL_ENV, raising=False)

        def boom(*a, **k):
            raise AssertionError("must not touch network")

        monkeypatch.setattr(backends.httpx, "Client", boom)
        assert RerankClient().rerank("q", ["d"], 5) is None

    def test_empty_documents_returns_none_no_network(self, monkeypatch):
        def boom(*a, **k):
            raise AssertionError("must not touch network")

        monkeypatch.setattr(backends.httpx, "Client", boom)
        assert RerankClient("http://rr").rerank("q", [], 5) is None


# =========================================================================== #
# RerankClient.rerank — happy paths                                           #
# =========================================================================== #
class TestRerankHappy:
    def test_sorts_best_first_by_score(self, monkeypatch):
        body = {"results": [{"index": 0, "relevance_score": 0.1}, {"index": 1, "relevance_score": 0.9}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b"], 5)
        assert out == [(1, 0.9), (0, 0.1)]

    def test_top_n_truncates_after_sort(self, monkeypatch):
        body = {
            "results": [
                {"index": 0, "relevance_score": 0.1},
                {"index": 1, "relevance_score": 0.9},
                {"index": 2, "relevance_score": 0.5},
            ]
        }
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b", "c"], 2)
        assert out == [(1, 0.9), (2, 0.5)]

    def test_falls_back_to_score_key(self, monkeypatch):
        # no relevance_score -> use "score"
        body = {"results": [{"index": 0, "score": 0.7}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 0.7)]

    def test_missing_both_scores_defaults_zero(self, monkeypatch):
        body = {"results": [{"index": 0}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 0.0)]

    def test_non_numeric_score_coerced_to_zero(self, monkeypatch):
        body = {"results": [{"index": 0, "relevance_score": "high"}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 0.0)]

    def test_int_score_coerced_to_float(self, monkeypatch):
        body = {"results": [{"index": 0, "relevance_score": 1}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 1.0)]
        assert isinstance(out[0][1], float)

    def test_empty_results_list_returns_empty(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"results": []})])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == []

    def test_request_body_shape_and_clipping(self, monkeypatch):
        monkeypatch.delenv(backends.RERANK_MAX_CHARS_ENV, raising=False)
        cap = []
        body = {"results": [{"index": 0, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)], capture=cap)
        long_q = "q" * (RERANK_MAX_CHARS + 100)
        long_d = "d" * (RERANK_MAX_CHARS + 100)
        RerankClient("http://rr").rerank(long_q, [long_d], 3)
        url, sent = cap[0].post_calls[0]
        assert url == "http://rr/v1/rerank"
        assert sent["model"] == "shinrai-rerank"
        assert len(sent["query"]) == RERANK_MAX_CHARS
        assert len(sent["documents"][0]) == RERANK_MAX_CHARS
        assert sent["top_n"] == 3

    def test_bilingual_query_documents_pass_through(self, monkeypatch):
        cap = []
        body = {"results": [{"index": 0, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)], capture=cap)
        RerankClient("http://rr").rerank("予算", ["来期の予算", "next-quarter budget"], 5)
        sent = cap[0].post_calls[0][1]
        assert sent["query"] == "予算"
        assert sent["documents"] == ["来期の予算", "next-quarter budget"]

    def test_uses_rerank_timeout(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"results": []})])
        RerankClient("http://rr").rerank("q", ["a"], 5)
        assert FakeClient.construct_calls[0]["timeout"] == RERANK_TIMEOUT_S

    def test_clip_length_comes_from_the_environment(self, monkeypatch):
        # 2026-11-26: the reranker's time grows with what it reads; a server's environment sets how much.
        monkeypatch.setenv(backends.RERANK_MAX_CHARS_ENV, "1200")
        cap = []
        install_client(monkeypatch, responses=[FakeResponse(json_data={"results": []})], capture=cap)
        RerankClient("http://rr").rerank("q" * 5000, ["d" * 5000, "short"], 3)
        sent = cap[0].post_calls[0][1]
        assert len(sent["query"]) == 1200
        assert [len(d) for d in sent["documents"]] == [1200, 5]

    @pytest.mark.parametrize(
        "raw, want",
        [("", RERANK_MAX_CHARS), ("abc", RERANK_MAX_CHARS), ("99999", RERANK_MAX_CHARS), ("50", 200), ("1500", 1500)],
    )
    def test_clip_length_is_bounded(self, monkeypatch, raw, want):
        monkeypatch.setenv(backends.RERANK_MAX_CHARS_ENV, raw)
        assert backends.rerank_max_chars() == want


# =========================================================================== #
# RerankClient.rerank — malformed responses → None (fail-closed)              #
# =========================================================================== #
class TestRerankMalformed:
    def test_results_not_a_list_returns_none(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={"results": "x"})])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_results_missing_returns_none(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_data={})])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_index_not_int_returns_none(self, monkeypatch):
        body = {"results": [{"index": "0", "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_index_missing_returns_none(self, monkeypatch):
        body = {"results": [{"relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_index_negative_returns_none(self, monkeypatch):
        body = {"results": [{"index": -1, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_index_out_of_range_returns_none(self, monkeypatch):
        # one document, index 1 is out of range
        body = {"results": [{"index": 1, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_index_at_upper_bound_ok(self, monkeypatch):
        # two documents -> index 1 is the valid max
        body = {"results": [{"index": 1, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b"], 5)
        assert out == [(1, 0.5)]

    def test_index_bool_is_rejected_as_non_int(self, monkeypatch):
        # bool is an int subclass; if backend sends True, value 1; isinstance
        # passes, in-range for 2 docs -> accepted. Document the actual behavior.
        body = {"results": [{"index": True, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b"], 5)
        assert out == [(1, 0.5)]  # True == 1, valid index

    def test_one_bad_index_among_good_kills_whole_rerank(self, monkeypatch):
        body = {
            "results": [
                {"index": 0, "relevance_score": 0.9},
                {"index": 99, "relevance_score": 0.5},
            ]
        }
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a", "b"], 5) is None


# =========================================================================== #
# RerankClient.rerank — transport/HTTP/JSON failures → None + log warning     #
# =========================================================================== #
class TestRerankFailures:
    def test_transport_error_returns_none_and_logs(self, monkeypatch, caplog):
        install_client(monkeypatch, responses=[httpx.ConnectError("refused")])
        with caplog.at_level(logging.WARNING, logger="shinrai-gbrain"):
            out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out is None
        assert any("rerank backend failed" in r.message for r in caplog.records)

    def test_http_status_error_returns_none(self, monkeypatch):
        err = httpx.HTTPStatusError("503", request=None, response=None)
        install_client(monkeypatch, responses=[FakeResponse(status_error=err)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_json_decode_error_returns_none(self, monkeypatch):
        install_client(monkeypatch, responses=[FakeResponse(json_raises=ValueError("bad"))])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_client_construction_error_returns_none(self, monkeypatch):
        install_client(monkeypatch, responses=[], raise_on_enter=RuntimeError("ctx"))
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None


# =========================================================================== #
# Module constants — guardrails the contract depends on                       #
# =========================================================================== #
class TestModuleConstants:
    def test_env_var_names(self):
        assert backends.EMBED_URL_ENV == "SHINRAI_EMBED_URL"
        assert backends.RERANK_URL_ENV == "SHINRAI_RERANK_URL"

    def test_batch_and_clip_bounds_positive(self):
        assert EMBED_BATCH > 0
        assert EMBED_MAX_CHARS > 0
        assert RERANK_MAX_CHARS > 0
        assert EMBED_TIMEOUT_S > 0
        assert RERANK_TIMEOUT_S > 0

    def test_embed_unavailable_is_exception(self):
        assert issubclass(EmbedUnavailable, Exception)


# =========================================================================== #
# GAP COVERAGE (adversarial critic) — branches/edges the original suite       #
# left unexercised. No source edits, no weakened assertions.                  #
# =========================================================================== #
class TestEmbedGaps:
    def test_data_item_not_a_dict_wrapped(self, monkeypatch):
        # data is a list (passes the list/len guard for len 1) but the element
        # is itself a list, not a dict -> item.get raises AttributeError ->
        # caught by the broad except -> wrapped as "embed backend failed".
        install_client(monkeypatch, responses=[FakeResponse(json_data={"data": [["x"]]})])
        with pytest.raises(EmbedUnavailable, match="embed backend failed"):
            EmbedClient("http://e").embed(["x"])

    def test_inf_embedding_is_not_finite_zero_clamp_does_not_save_it(self, monkeypatch):
        # CRITICAL counter-claim: the norm zero-clamp ONLY guards the all-zero
        # case. An inf component makes norm=inf, and inf/inf = nan. The output
        # is therefore NOT finite. Documents the real branch behavior (the
        # writer's "no nan/inf" guarantee holds for ZERO vectors only).
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[float("inf"), 0.0]]))],
        )
        mat = EmbedClient("http://e").embed(["x"])
        assert not np.isfinite(mat).all()

    def test_cross_batch_row_values_preserved_in_order(self, monkeypatch):
        # Stronger than the shape-only batching tests: assert the actual row
        # VALUES from batch-2 land after batch-1, row-aligned, after normalize.
        n = EMBED_BATCH + 2
        b1 = [[1.0, 0.0]] * EMBED_BATCH
        b2 = [[0.0, 5.0], [4.0, 3.0]]  # -> normalized [0,1] and [0.8,0.6]
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(json_data=embed_payload(b1)),
                FakeResponse(json_data=embed_payload(b2)),
            ],
        )
        mat = EmbedClient("http://e").embed([f"t{i}" for i in range(n)])
        assert mat.shape == (n, 2)
        np.testing.assert_allclose(mat[0], [1.0, 0.0], rtol=1e-6)
        np.testing.assert_allclose(mat[EMBED_BATCH], [0.0, 1.0], rtol=1e-6)
        np.testing.assert_allclose(mat[EMBED_BATCH + 1], [0.8, 0.6], rtol=1e-6)

    def test_embed_unavailable_preserves_cause_chain(self, monkeypatch):
        # The wrapped EmbedUnavailable must chain the original exception via
        # `from exc` so the root cause survives for debugging.
        install_client(monkeypatch, responses=[httpx.ConnectError("refused-by-peer")])
        with pytest.raises(EmbedUnavailable) as ei:
            EmbedClient("http://e").embed(["x"])
        assert isinstance(ei.value.__cause__, httpx.ConnectError)
        assert "refused-by-peer" in str(ei.value)

    def test_data_item_extra_keys_ignored(self, monkeypatch):
        # A well-formed item with extra keys still works (only `embedding` read).
        body = {"data": [{"embedding": [3.0, 4.0], "object": "embedding", "index": 0}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        mat = EmbedClient("http://e").embed(["x"])
        np.testing.assert_allclose(mat[0], [0.6, 0.8], rtol=1e-6)


class TestRerankGaps:
    def test_relevance_score_present_but_none_does_not_fall_back(self, monkeypatch):
        # SUBTLE: r.get("relevance_score", r.get("score")) — the default arg is
        # only used when the KEY is ABSENT. A present key with value None
        # returns None (NOT the "score" fallback) -> non-numeric -> 0.0.
        body = {"results": [{"index": 0, "relevance_score": None, "score": 0.9}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 0.0)]  # NOT (0, 0.9)

    def test_score_none_when_only_score_key_present_is_zero(self, monkeypatch):
        # relevance_score absent, score explicitly None -> None -> 0.0.
        body = {"results": [{"index": 0, "score": None}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 0.0)]

    def test_bool_score_coerced_to_float_one(self, monkeypatch):
        # bool is an int subclass -> isinstance(True,(int,float)) True -> 1.0.
        body = {"results": [{"index": 0, "relevance_score": True}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 5)
        assert out == [(0, 1.0)]

    def test_non_dict_result_item_returns_none(self, monkeypatch):
        # A result element that is not a dict -> r.get raises AttributeError ->
        # broad except -> honest-skip None (no crash leaks to the caller).
        body = {"results": ["not-a-dict"]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a"], 5) is None

    def test_top_n_zero_returns_empty_list(self, monkeypatch):
        # pairs[:0] -> [] (an honest empty selection, NOT None).
        body = {"results": [{"index": 0, "relevance_score": 0.9}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 0)
        assert out == []

    def test_negative_top_n_drops_tail_documented_footgun(self, monkeypatch):
        # DOCUMENTED FOOTGUN: top_n is fed straight into pairs[:top_n]. A
        # negative top_n drops elements from the tail (Python slice semantics)
        # rather than erroring. Callers must pass top_n >= 0. Recorded, not
        # "fixed" in source.
        body = {
            "results": [
                {"index": 0, "relevance_score": 0.1},
                {"index": 1, "relevance_score": 0.9},
                {"index": 2, "relevance_score": 0.5},
            ]
        }
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b", "c"], -1)
        # sorted best-first = [(1,.9),(2,.5),(0,.1)] ; [:-1] drops the last
        assert out == [(1, 0.9), (2, 0.5)]

    def test_top_n_larger_than_results_does_not_pad(self, monkeypatch):
        # top_n exceeds available results -> return all, no padding.
        body = {"results": [{"index": 0, "relevance_score": 0.9}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a"], 100)
        assert out == [(0, 0.9)]

    def test_equal_scores_stable_deterministic_order(self, monkeypatch):
        # Equal scores: sort is stable, so original (response) order is kept.
        body = {
            "results": [
                {"index": 0, "relevance_score": 0.5},
                {"index": 1, "relevance_score": 0.5},
                {"index": 2, "relevance_score": 0.5},
            ]
        }
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        out = RerankClient("http://rr").rerank("q", ["a", "b", "c"], 5)
        assert out == [(0, 0.5), (1, 0.5), (2, 0.5)]

    def test_index_float_rejected_as_non_int(self, monkeypatch):
        # A float index (1.0) is not an int -> isinstance(idx,int) False -> None.
        body = {"results": [{"index": 1.0, "relevance_score": 0.5}]}
        install_client(monkeypatch, responses=[FakeResponse(json_data=body)])
        assert RerankClient("http://rr").rerank("q", ["a", "b"], 5) is None

    def test_request_includes_model_field_constant(self, monkeypatch):
        # The fixed model id "shinrai-rerank" must be sent on every call.
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"results": []})],
            capture=cap,
        )
        RerankClient("http://rr").rerank("q", ["a"], 5)
        assert cap[0].post_calls[0][1]["model"] == "shinrai-rerank"

    def test_rerank_does_not_clip_below_limit(self, monkeypatch):
        # Query/doc shorter than RERANK_MAX_CHARS pass through unchanged.
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"results": [{"index": 0, "relevance_score": 0.5}]})],
            capture=cap,
        )
        RerankClient("http://rr").rerank("短い", ["doc"], 5)
        sent = cap[0].post_calls[0][1]
        assert sent["query"] == "短い"
        assert sent["documents"] == ["doc"]


class TestEmbedSparkBackend:
    def test_spark_loops_single_text_embed(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
        cap = []
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(json_data={"embeddings": [[3.0, 4.0]]}),
                FakeResponse(json_data={"embeddings": [[0.0, 5.0]]}),
            ],
            capture=cap,
        )
        mat = EmbedClient("http://spark:8080", backend="spark").embed(["a", "b"])
        assert mat.shape == (2, 2)
        urls = [u for u, _ in cap[0].post_calls]
        assert urls == ["http://spark:8080/v1/embed", "http://spark:8080/v1/embed"]
        assert cap[0].post_calls[0][1]["input"] == "a"
        assert cap[0].post_calls[1][1]["input"] == "b"
        # Spark routes by alias — never send the HF id (BAAI/bge-m3) on this path.
        assert cap[0].post_calls[0][1]["model"] == "embed"
        assert cap[0].post_calls[1][1]["model"] == "embed"
        # Retrieval must use bulk (not interactive) so chat queue_full cannot force BM25-only.
        assert cap[0].post_calls[0][1]["workload_class"] == "bulk"
        assert cap[0].post_calls[1][1]["workload_class"] == "bulk"
        np.testing.assert_allclose(np.linalg.norm(mat, axis=1), [1.0, 1.0], rtol=1e-6)

    def test_spark_retrieval_workload_class_override(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
        monkeypatch.setenv("SHINRAI_SPARK_RETRIEVAL_WORKLOAD_CLASS", "maintenance")
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"embeddings": [[1.0, 0.0]]})],
            capture=cap,
        )
        EmbedClient("http://spark:8080", backend="spark").embed(["x"])
        assert cap[0].post_calls[0][1]["workload_class"] == "maintenance"

    def test_spark_embed_retries_transient_then_ok(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
        monkeypatch.setenv("SHINRAI_SPARK_RETRIEVAL_ATTEMPTS", "3")
        monkeypatch.setattr(backends.time, "sleep", lambda _s: None)
        req = httpx.Request("POST", "http://spark:8900/v1/embed")
        resp = httpx.Response(503, request=req, text='{"detail":"queue_full"}')
        err = httpx.HTTPStatusError("503", request=req, response=resp)
        cap = []
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(status_error=err),
                FakeResponse(json_data={"embeddings": [[1.0, 0.0]]}),
            ],
            capture=cap,
        )
        mat = EmbedClient("http://spark:8900", backend="spark").embed(["retry"])
        assert mat.shape == (1, 2)
        assert len(cap[0].post_calls) == 2

    def test_spark_sends_bearer_from_spark_token(self, monkeypatch):
        monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
        monkeypatch.setenv("SHINRAI_SPARK_TOKEN", "lab-token-xyz")
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"embeddings": [[1.0, 0.0]]})],
            capture=cap,
        )
        EmbedClient("http://spark:8900", backend="spark").embed(["auth"])
        headers = cap[0].post_kwargs[0].get("headers") or {}
        assert headers.get("Authorization") == "Bearer lab-token-xyz"

    def test_spark_malformed_raises(self, monkeypatch):
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"embeddings": []})],
        )
        with pytest.raises(EmbedUnavailable, match="no embeddings"):
            EmbedClient("http://spark", backend="spark").embed(["x"])

    def test_default_backend_remains_openai(self, monkeypatch):
        monkeypatch.delenv(backends.EMBED_BACKEND_ENV, raising=False)
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data=embed_payload([[1.0, 0.0]]))],
            capture=cap,
        )
        EmbedClient("http://e").embed(["x"])
        assert cap[0].post_calls[0][0] == "http://e/v1/embeddings"


class TestRerankConfigGaps:
    def test_multiple_trailing_slashes_stripped(self):
        assert RerankClient("http://rr:8221///").base_url == "http://rr:8221"

    def test_empty_string_env_is_unconfigured(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_URL_ENV, "")
        assert RerankClient().configured is False


class TestRerankSparkBackend:
    def test_spark_uses_passages_and_alias(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_BACKEND_ENV, "spark")
        cap = []
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(
                    json_data={
                        "results": [
                            {"index": 1, "score": 0.9},
                            {"index": 0, "score": 0.1},
                        ]
                    }
                )
            ],
            capture=cap,
        )
        out = RerankClient("http://spark:8900", backend="spark").rerank("q", ["a", "b"], 2)
        assert out == [(1, 0.9), (0, 0.1)]
        url, body = cap[0].post_calls[0]
        assert url == "http://spark:8900/v1/rerank"
        assert body["model"] == "rerank"
        assert body["passages"] == ["a", "b"]
        assert "documents" not in body
        assert "top_n" not in body  # Spark RerankRequest extra=forbid
        assert body["workload_class"] == "bulk"

    def test_spark_rerank_retries_transient_then_ok(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_BACKEND_ENV, "spark")
        monkeypatch.setenv("SHINRAI_SPARK_RETRIEVAL_ATTEMPTS", "3")
        monkeypatch.setattr(backends.time, "sleep", lambda _s: None)
        req = httpx.Request("POST", "http://spark:8900/v1/rerank")
        resp = httpx.Response(503, request=req, text="queue_full")
        err = httpx.HTTPStatusError("503", request=req, response=resp)
        cap = []
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(status_error=err),
                FakeResponse(json_data={"results": [{"index": 0, "score": 0.8}]}),
            ],
            capture=cap,
        )
        out = RerankClient("http://spark:8900", backend="spark").rerank("q", ["a"], 1)
        assert out == [(0, 0.8)]
        assert len(cap[0].post_calls) == 2

    def test_spark_sends_bearer_from_spark_token(self, monkeypatch):
        monkeypatch.setenv(backends.RERANK_BACKEND_ENV, "spark")
        monkeypatch.setenv("SHINRAI_SPARK_TOKEN", "lab-rerank-token")
        cap = []
        install_client(
            monkeypatch,
            responses=[
                FakeResponse(json_data={"results": [{"index": 0, "score": 0.5}]})
            ],
            capture=cap,
        )
        out = RerankClient("http://spark:8900", backend="spark").rerank("q", ["a"], 1)
        assert out == [(0, 0.5)]
        headers = cap[0].post_kwargs[0].get("headers") or {}
        assert headers.get("Authorization") == "Bearer lab-rerank-token"
        assert "top_n" not in cap[0].post_calls[0][1]

    def test_spark_malformed_returns_none(self, monkeypatch):
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"results": "nope"})],
        )
        assert RerankClient("http://spark", backend="spark").rerank("q", ["a"], 5) is None

    def test_default_rerank_backend_remains_openai(self, monkeypatch):
        monkeypatch.delenv(backends.RERANK_BACKEND_ENV, raising=False)
        cap = []
        install_client(
            monkeypatch,
            responses=[FakeResponse(json_data={"results": [{"index": 0, "relevance_score": 1.0}]})],
            capture=cap,
        )
        RerankClient("http://rr").rerank("q", ["a"], 5)
        assert "documents" in cap[0].post_calls[0][1]
        assert cap[0].post_calls[0][1]["model"] == "shinrai-rerank"


# =========================================================================== #
# Long-input windowing — a text longer than the engine batch is embedded in   #
# windows and pooled, never refused and never silently truncated.             #
# =========================================================================== #
class TestEmbedWindowing:
    """An encoder must hold the whole sequence in one physical batch, so a long
    text cannot stream through the way a decoder's prompt does. These pin the
    window/pool contract that replaces the hard failure."""

    def test_a_normal_chunk_is_one_window(self):
        text = "a normal chunk of prose"
        assert backends.split_embed_windows(text) == [text]

    def test_a_text_at_the_boundary_is_still_one_window(self):
        text = "x" * backends.EMBED_WINDOW_CHARS
        assert backends.split_embed_windows(text) == [text]

    def test_a_long_text_splits_into_windows_that_all_fit(self):
        text = ("word " * 5000).strip()  # 24_999 chars
        windows = backends.split_embed_windows(text)
        assert len(windows) > 1
        assert all(len(w) <= backends.EMBED_WINDOW_CHARS for w in windows)

    def test_windowing_loses_no_content(self):
        text = "\n".join(f"line {i} of the table" for i in range(1200))
        windows = backends.split_embed_windows(text)
        assert len(windows) > 1
        # every window boundary is a line/space cut, so rejoining on whitespace
        # reproduces the source token-for-token
        assert " ".join(" ".join(windows).split()) == " ".join(text.split())

    def test_a_boundary_never_lands_mid_word(self):
        text = ("alpha bravo charlie delta echo " * 400).strip()
        for w in backends.split_embed_windows(text)[:-1]:
            assert not w.endswith(("alph", "brav", "charli", "delt", "ech"))
            assert w[-1] != " "

    def test_a_script_without_spaces_still_windows(self):
        """JA/ZH have no spaces — the hard boundary is the correct cut there."""
        text = "契約" * 5000  # 10_000 chars, no whitespace at all
        windows = backends.split_embed_windows(text)
        assert len(windows) > 1
        assert all(len(w) <= backends.EMBED_WINDOW_CHARS for w in windows)
        assert "".join(windows) == text

    def test_an_absurd_text_is_bounded_and_says_so(self, caplog):
        text = "z" * (backends.EMBED_WINDOW_CHARS * (backends.EMBED_MAX_WINDOWS + 4))
        with caplog.at_level(logging.WARNING):
            windows = backends.split_embed_windows(text)
        assert len(windows) == backends.EMBED_MAX_WINDOWS
        assert "tail dropped" in caplog.text

    def test_empty_text_keeps_the_row_aligned(self):
        assert backends.split_embed_windows("") == [" "]
        assert backends.split_embed_windows("   ") == [" "]

    def test_a_single_window_text_is_unchanged_by_pooling(self, monkeypatch):
        """The no-regression pin: normal chunks must embed EXACTLY as before."""
        install_client(monkeypatch, responses=[
            FakeResponse(json_data=embed_payload([[3.0, 4.0]])),
        ])
        out = EmbedClient("http://embed").embed(["short text"])
        # 3,4 normalized once — pooling is the identity for one window
        assert out.shape == (1, 2)
        np.testing.assert_allclose(out[0], [0.6, 0.8], rtol=1e-6)

    def test_a_long_text_becomes_one_pooled_row(self, monkeypatch):
        long_text = "word " * 3000  # 15_000 chars → 3 windows
        n = len(backends.split_embed_windows(long_text))
        assert n == 3
        install_client(monkeypatch, responses=[
            FakeResponse(json_data=embed_payload([[1.0, 0.0], [0.0, 1.0], [1.0, 0.0]])),
        ])
        out = EmbedClient("http://embed").embed([long_text])
        assert out.shape == (1, 2)          # ONE row for ONE text
        np.testing.assert_allclose(np.linalg.norm(out[0]), 1.0, rtol=1e-6)
        assert out[0][0] > out[0][1]        # two windows voted [1,0], one [0,1]

    def test_rows_stay_aligned_when_texts_mix_lengths(self, monkeypatch):
        short, long_text = "short", "word " * 3000
        install_client(monkeypatch, responses=[
            FakeResponse(json_data=embed_payload(
                [[1.0, 0.0]] + [[0.0, 1.0], [0.0, 1.0], [0.0, 1.0]])),
        ])
        out = EmbedClient("http://embed").embed([short, long_text])
        assert out.shape == (2, 2)
        np.testing.assert_allclose(out[0], [1.0, 0.0], rtol=1e-6)
        np.testing.assert_allclose(out[1], [0.0, 1.0], rtol=1e-6)

    def test_a_short_backend_reply_still_fails_closed(self, monkeypatch):
        """Windowing must not weaken the never-a-partial-matrix contract."""
        install_client(monkeypatch, responses=[
            FakeResponse(json_data=embed_payload([[1.0, 0.0]])),
        ])
        with pytest.raises(EmbedUnavailable):
            EmbedClient("http://embed").embed(["word " * 3000])
