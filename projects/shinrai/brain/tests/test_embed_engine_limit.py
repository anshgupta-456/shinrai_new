"""An embedder with a small physical batch must not turn ONE long chunk into a refused document.

Found 2026-10-12, live: the vision pass read all 76 pages of a handwritten deck, then GBrain's /index answered 503 and the whole document
failed ("parsed, but the Brain was unavailable to index it"). The embedder on the model box (`llama.cpp`, bge-m3) runs with a 512-token
physical batch; for an encoder the whole input must fit in ONE batch, so any single text over ~512 tokens is refused:

    HTTP 500 {"error":{"message":"input (3002 tokens) is too large to process. increase the physical batch size (current batch size: 512)"}}

GBrain windowed long text at 6000 characters on the assumption of an 8192-token engine (the H200). A character count cannot be made safe for
every script at 512 tokens (CJK is ~1 token a character), so the fix reacts to the engine's own answer: a text it calls "too large" is split
in half and each half embedded, recursively, then pooled back into ONE vector (the same length-weighted pooling the windowing already
uses). Texts that fit cost exactly the one call they always cost; any OTHER failure is still a failure.
"""
from __future__ import annotations

import httpx
import numpy as np
import pytest
from shinrai_gbrain import backends
from shinrai_gbrain.backends import EmbedClient, EmbedUnavailable


class LimitEngine:
    """Stands in for httpx.Client: refuses any single text over `limit` characters, like a small physical batch."""

    def __init__(self, limit: int, *, other_error: int | None = None):
        self.limit = limit
        self.other_error = other_error
        self.calls: list[list[str]] = []

    def __call__(self, *args, **kwargs):  # httpx.Client(...)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, **kwargs):
        texts = list(json["input"])
        self.calls.append(texts)
        req = httpx.Request("POST", url)
        if self.other_error is not None:
            return httpx.Response(self.other_error, json={"error": {"message": "boom"}}, request=req)
        longest = max(len(t) for t in texts)
        if longest > self.limit:
            body = {"error": {"code": 500, "message": f"input ({longest} tokens) is too large to process. increase the physical batch size (current batch size: 512)", "type": "server_error"}}
            return httpx.Response(500, json=body, request=req)
        # Vectors that depend on the text, so pooling is observable: 'a...' points along x, 'b...' along y, anything else is [length, 1].
        def vec(t: str) -> list[float]:
            return [1.0, 0.0] if t.startswith("a") else [0.0, 1.0] if t.startswith("b") else [float(len(t)), 1.0]

        return httpx.Response(200, json={"data": [{"embedding": vec(t)} for t in texts]}, request=req)


def install(monkeypatch, limit: int, **kw) -> LimitEngine:
    engine = LimitEngine(limit, **kw)
    monkeypatch.setattr(backends.httpx, "Client", engine)
    return engine


def prose(n: int) -> str:
    words = ["handwritten", "notes", "reinforcement", "learning", "agent", "reward"]
    out, i = "", 0
    while len(out) < n:
        out += words[i % len(words)] + (" " if i % 7 else "\n")
        i += 1
    return out[:n]


def test_a_text_the_engine_calls_too_large_is_split_and_pooled_instead_of_failing_the_batch(monkeypatch):
    engine = install(monkeypatch, limit=1500)
    texts = ["short chunk", prose(5000), "another short one"]
    mat = EmbedClient("http://e").embed(texts)
    assert mat.shape == (3, 2), "a row for every text, no EmbedUnavailable"
    assert np.allclose(np.linalg.norm(mat, axis=1), 1.0, atol=1e-5)
    assert len(engine.calls[0]) == 3, "first the whole batch, as always"
    assert [len(c) for c in engine.calls[1:3]] == [1, 1], "then, after the refusal, text by text"


def test_texts_that_fit_cost_exactly_the_one_call_they_always_cost(monkeypatch):
    engine = install(monkeypatch, limit=1500)
    EmbedClient("http://e").embed(["a", "b" * 800, "c" * 1400])
    assert len(engine.calls) == 1
    assert engine.calls[0] == ["a", "b" * 800, "c" * 1400]


def test_the_pooled_vector_is_the_length_weighted_mean_of_the_halves(monkeypatch):
    install(monkeypatch, limit=1000)
    text = "x" * 1600  # 800 + 800: both halves fit, each embeds to [800, 1]
    mat = EmbedClient("http://e").embed([text])
    expected = np.asarray([800.0, 1.0], dtype=np.float32)
    expected = expected / np.linalg.norm(expected)
    assert np.allclose(mat[0], expected, atol=1e-5)


def test_halves_are_pooled_in_proportion_to_their_length(monkeypatch):
    install(monkeypatch, limit=1000)
    text = "a" * 700 + "\n" + "b" * 899  # cut at the line break: 701 and 899 characters
    mat = EmbedClient("http://e").embed([text])
    weighted = np.asarray([701.0, 899.0], dtype=np.float32)
    weighted /= np.linalg.norm(weighted)  # 0.615, 0.789
    assert np.allclose(mat[0], weighted, atol=1e-4)
    assert not np.allclose(mat[0], [0.7071, 0.7071], atol=0.05), "an unweighted mean would be 0.707, 0.707"


def test_a_text_many_times_over_the_limit_keeps_splitting_until_every_piece_fits(monkeypatch):
    engine = install(monkeypatch, limit=300)
    mat = EmbedClient("http://e").embed([prose(5000)])
    assert mat.shape == (1, 2)
    sent = [t for call in engine.calls for t in call]
    accepted = [t for t in sent if len(t) <= 300]
    assert len(accepted) >= 5000 // 300, "the whole text was embedded, piece by piece"
    assert sum(len(t) for t in accepted) >= 4900, "nothing was dropped"


def test_japanese_text_without_spaces_splits_too(monkeypatch):
    install(monkeypatch, limit=400)
    ja = "議事録の決定事項です。" * 150  # 1500 characters, no spaces
    mat = EmbedClient("http://e").embed([ja])
    assert mat.shape == (1, 2)


def test_a_refusal_for_any_other_reason_is_still_a_failure_and_is_not_retried(monkeypatch):
    engine = install(monkeypatch, limit=10_000, other_error=500)
    with pytest.raises(EmbedUnavailable):
        EmbedClient("http://e").embed(["anything " * 40])
    assert len(engine.calls) == 1, "an engine that is merely broken is not hammered with halves"


def test_a_text_that_cannot_be_split_further_fails_instead_of_looping(monkeypatch):
    engine = install(monkeypatch, limit=0)  # refuses everything as "too large"
    with pytest.raises(EmbedUnavailable):
        EmbedClient("http://e").embed(["y" * 5000])
    assert len(engine.calls) < 600, "bounded, not an endless halving"


def test_one_oversized_text_does_not_cost_the_rest_of_its_batch_their_vectors(monkeypatch):
    install(monkeypatch, limit=1000)
    texts = [f"chunk {i}" for i in range(10)] + [prose(4000)] + [f"tail {i}" for i in range(5)]
    mat = EmbedClient("http://e").embed(texts)
    assert mat.shape == (16, 2)
    # a short text still embeds to its own length: [len, 1] normalised
    first = np.asarray([len("chunk 0"), 1.0], dtype=np.float32)
    assert np.allclose(mat[0], first / np.linalg.norm(first), atol=1e-5)
