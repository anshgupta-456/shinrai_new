"""Stage 6.5 — calibrated abstention.

When /search omits ``min_score``, GBrain drops non-positive rerank logits.
Live handwritten eval: rank-1 hits are typically +2…+7; tail junk is often
negative. RRF-degrade scores stay ~0.01, so a floor of 0.0 does not wipe
the honest-skip path. Body ``min_score`` still wins.
``SHINRAI_GBRAIN_MIN_SCORE=off`` restores the pre-6.5 keep-everything path.

Cited ``content`` is untouched (TRUST). ANN / HNSW is out of scope.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from shinrai_gbrain.server import _configured_min_score, build_app
from tests.conftest import FakeEmbed, NS


class SignedRerank:
    """Assigns a signed logit from a substring needle; default is negative."""

    def __init__(self, scores_by_needle: dict[str, float], default: float = -1.0):
        self.scores_by_needle = scores_by_needle
        self.default = default

    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        scored = []
        for i, doc in enumerate(documents):
            score = self.default
            for needle, value in self.scores_by_needle.items():
                if needle in doc:
                    score = value
                    break
            scored.append((i, score))
        scored.sort(key=lambda item: -item[1])
        return scored[:top_n]


class FailRerank:
    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        return None


def _client(tmp_path, rerank):
    return TestClient(
        build_app(embed=FakeEmbed(), rerank=rerank, data_dir=str(tmp_path / "gbrain"))
    )


def _index_keep_and_junk(client):
    r = client.post(
        "/index",
        json={
            **NS,
            "document_id": "d",
            "title": "IR",
            "chunks": [
                {"index": 0, "content": "keep: cash from operations 340.1"},
                {"index": 1, "content": "junk: unrelated boilerplate footer"},
            ],
        },
    )
    assert r.status_code == 200


def _search(client, **kw):
    return client.post("/search", json={**NS, "query": "keep: cash from operations", "top_k": 8, **kw})


def test_default_floor_drops_negative_rerank_keeps_positive(tmp_path):
    client = _client(tmp_path, SignedRerank({"keep:": 1.5, "junk:": -0.2}))
    _index_keep_and_junk(client)
    body = _search(client).json()
    assert body["abstained"] is False
    contents = [h["content"] for h in body["results"]]
    assert any("keep:" in c for c in contents)
    assert not any("junk:" in c for c in contents)


def test_all_negative_rerank_abstains(tmp_path):
    client = _client(tmp_path, SignedRerank({}, default=-0.5))
    _index_keep_and_junk(client)
    body = _search(client).json()
    assert body["results"] == []
    assert body["abstained"] is True


def test_env_off_keeps_negative_rerank(monkeypatch, tmp_path):
    monkeypatch.setenv("SHINRAI_GBRAIN_MIN_SCORE", "off")
    client = _client(tmp_path, SignedRerank({"keep:": 1.5, "junk:": -0.2}))
    _index_keep_and_junk(client)
    body = _search(client).json()
    contents = [h["content"] for h in body["results"]]
    assert any("keep:" in c for c in contents)
    assert any("junk:" in c for c in contents)
    assert body["abstained"] is False


def test_body_min_score_overrides_default_floor(tmp_path):
    client = _client(tmp_path, SignedRerank({"keep:": 1.5, "junk:": -0.2}))
    _index_keep_and_junk(client)
    high = _search(client, min_score=2.0).json()
    assert high["results"] == [] and high["abstained"] is True
    low = _search(client, min_score=-1.0).json()
    contents = [h["content"] for h in low["results"]]
    assert any("keep:" in c for c in contents)
    assert any("junk:" in c for c in contents)


def test_configured_min_score_parses_env(monkeypatch):
    monkeypatch.delenv("SHINRAI_GBRAIN_MIN_SCORE", raising=False)
    assert _configured_min_score() == 0.0
    monkeypatch.setenv("SHINRAI_GBRAIN_MIN_SCORE", "off")
    assert _configured_min_score() is None
    monkeypatch.setenv("SHINRAI_GBRAIN_MIN_SCORE", "1.4")
    assert _configured_min_score() == 1.4
    monkeypatch.setenv("SHINRAI_GBRAIN_MIN_SCORE", "bogus")
    assert _configured_min_score() == 0.0


def test_env_numeric_raises_the_floor(monkeypatch, tmp_path):
    monkeypatch.setenv("SHINRAI_GBRAIN_MIN_SCORE", "1.4")
    client = _client(
        tmp_path,
        SignedRerank({"keep:": 1.5, "junk:": 1.2}, default=1.2),
    )
    _index_keep_and_junk(client)
    body = _search(client).json()
    contents = [h["content"] for h in body["results"]]
    assert any("keep:" in c for c in contents)
    assert not any("junk:" in c for c in contents)


def test_rrf_degrade_survives_default_floor(tmp_path):
    """Rerank skip → RRF scores are ~0.01. Floor 0.0 must not wipe them."""
    client = _client(tmp_path, FailRerank())
    _index_keep_and_junk(client)
    body = _search(client).json()
    assert body["results"]
    assert body["abstained"] is False
    assert body.get("rerank_used") is False
