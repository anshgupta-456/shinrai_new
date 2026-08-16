"""Hermetic platform ingest embed path: GBrain /index → Spark /v1/embed → /search.

Core BE does not embed on the product plane — GBrain owns EmbedClient. This is the
smallest E2E for SHINRAI_EMBED_BACKEND=spark (+ Bearer) without a live H200.
"""
from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from shinrai_gbrain import backends
from shinrai_gbrain.server import build_app
import shinrai_gbrain.server as _server
from tests.test_backends_unit import FakeResponse, install_client

# Same fixture limitation as conftest: identity header shifts FakeEmbed tags.
# Here we use real EmbedClient + fixed vectors, but keep header off for BM25 clarity.
_server.IDENTITY_HEADER_ENABLED = False

DIM = 1024
PHRASE = "platform-spark-cutover-unique-phrase-ζ"


def _vec(seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    v = rng.standard_normal(DIM).astype(np.float32)
    v /= np.linalg.norm(v) or 1.0
    return v.tolist()


@pytest.fixture()
def spark_gbrain(tmp_path, monkeypatch):
    monkeypatch.setenv(backends.EMBED_URL_ENV, "http://spark-fake:8900")
    monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
    monkeypatch.setenv("SHINRAI_SPARK_TOKEN", "lab-cutover-token")
    monkeypatch.setenv("SHINRAI_SPARK_EMBED_MODEL", "embed")
    monkeypatch.delenv(backends.RERANK_URL_ENV, raising=False)
    monkeypatch.delenv(backends.RERANK_BACKEND_ENV, raising=False)

    # index: 1 chunk embed; search: 1 query embed
    cap: list = []
    install_client(
        monkeypatch,
        responses=[
            FakeResponse(json_data={"embeddings": [_vec(1)], "dimensions": DIM}),
            FakeResponse(json_data={"embeddings": [_vec(1)], "dimensions": DIM}),
        ],
        capture=cap,
    )

    app = build_app(data_dir=str(tmp_path / "gbrain"))
    client = TestClient(app)
    return client, cap


def test_spark_index_search_roundtrip_sends_bearer(spark_gbrain):
    client, cap = spark_gbrain

    indexed = client.post(
        "/index",
        json={
            "tenant_id": "tenant-corp",
            "product": "corporate",
            "document_id": "doc-spark-e2e",
            "title": "Cutover",
            "chunks": [{"index": 0, "content": f"Intro. {PHRASE} outro."}],
        },
    )
    assert indexed.status_code == 200, indexed.text
    assert indexed.json().get("chunks_indexed", indexed.json().get("indexed", 1)) >= 1

    assert len(cap) >= 1
    assert len(cap[0].post_calls) >= 1
    url, body = cap[0].post_calls[0]
    assert url.endswith("/v1/embed")
    assert body["model"] == "embed"
    assert "documents" not in body
    headers = cap[0].post_kwargs[0].get("headers") or {}
    assert headers.get("Authorization") == "Bearer lab-cutover-token"

    searched = client.post(
        "/search",
        json={
            "tenant_id": "tenant-corp",
            "product": "corporate",
            "query": PHRASE,
            "top_k": 5,
        },
    )
    assert searched.status_code == 200, searched.text
    payload = searched.json()
    assert payload.get("dense_used") is True
    results = payload.get("results") or []
    assert results, payload
    assert any(PHRASE in (r.get("content") or "") for r in results)


def test_spark_index_without_token_still_posts_when_optional(tmp_path, monkeypatch):
    """Unset token: spark backend still works under fake identity; no Authorization header."""
    monkeypatch.setenv(backends.EMBED_URL_ENV, "http://spark-fake:8900")
    monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
    monkeypatch.delenv("SHINRAI_SPARK_TOKEN", raising=False)
    monkeypatch.delenv("SHINRAI_EMBED_TOKEN", raising=False)
    monkeypatch.delenv(backends.RERANK_URL_ENV, raising=False)

    cap: list = []
    install_client(
        monkeypatch,
        responses=[FakeResponse(json_data={"embeddings": [_vec(2)], "dimensions": DIM})],
        capture=cap,
    )
    app = build_app(data_dir=str(tmp_path / "gbrain-notoken"))
    client = TestClient(app)
    r = client.post(
        "/index",
        json={
            "tenant_id": "tenant-corp",
            "product": "corporate",
            "document_id": "d2",
            "title": "t",
            "chunks": [{"index": 0, "content": "no auth token path"}],
        },
    )
    assert r.status_code == 200, r.text
    headers = cap[0].post_kwargs[0].get("headers") or {}
    assert "Authorization" not in headers


def test_spark_search_rerank_sends_bearer_and_omits_top_n(tmp_path, monkeypatch):
    """GBrain /search with SHINRAI_RERANK_BACKEND=spark: Bearer + passages, no top_n."""
    monkeypatch.setenv(backends.EMBED_URL_ENV, "http://spark-fake:8900")
    monkeypatch.setenv(backends.EMBED_BACKEND_ENV, "spark")
    monkeypatch.setenv(backends.RERANK_URL_ENV, "http://spark-fake:8900")
    monkeypatch.setenv(backends.RERANK_BACKEND_ENV, "spark")
    monkeypatch.setenv("SHINRAI_SPARK_TOKEN", "lab-cutover-token")
    monkeypatch.setenv("SHINRAI_SPARK_EMBED_MODEL", "embed")
    monkeypatch.setenv("SHINRAI_SPARK_RERANK_MODEL", "rerank")

    class RoutingFake:
        construct_calls: list = []

        def __init__(self):
            self.post_calls: list = []
            self.post_kwargs: list = []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json=None, **kwargs):
            self.post_calls.append((url, json))
            self.post_kwargs.append(kwargs)
            if str(url).endswith("/v1/embed"):
                return FakeResponse(json_data={"embeddings": [_vec(7)], "dimensions": DIM})
            if str(url).endswith("/v1/rerank"):
                return FakeResponse(json_data={"results": [{"index": 0, "score": 0.97}]})
            raise AssertionError(f"unexpected spark URL: {url}")

    shared = RoutingFake()

    def factory(*args, **kwargs):
        RoutingFake.construct_calls.append(kwargs)
        return shared

    monkeypatch.setattr(backends.httpx, "Client", factory)

    app = build_app(data_dir=str(tmp_path / "gbrain-rr"))
    client = TestClient(app)

    indexed = client.post(
        "/index",
        json={
            "tenant_id": "tenant-corp",
            "product": "corporate",
            "document_id": "doc-spark-rr",
            "title": "Rerank cutover",
            "chunks": [{"index": 0, "content": f"Body. {PHRASE} tail."}],
        },
    )
    assert indexed.status_code == 200, indexed.text

    searched = client.post(
        "/search",
        json={
            "tenant_id": "tenant-corp",
            "product": "corporate",
            "query": PHRASE,
            "top_k": 5,
        },
    )
    assert searched.status_code == 200, searched.text
    payload = searched.json()
    assert payload.get("dense_used") is True
    assert payload.get("rerank_used") is True
    assert any(PHRASE in (r.get("content") or "") for r in (payload.get("results") or []))

    embed_calls = [(u, b, kw) for (u, b), kw in zip(shared.post_calls, shared.post_kwargs) if u.endswith("/v1/embed")]
    rerank_calls = [(u, b, kw) for (u, b), kw in zip(shared.post_calls, shared.post_kwargs) if u.endswith("/v1/rerank")]
    assert embed_calls, shared.post_calls
    assert len(rerank_calls) == 1, shared.post_calls
    _, rbody, rkw = rerank_calls[0]
    assert rbody["model"] == "rerank"
    assert "passages" in rbody and isinstance(rbody["passages"], list)
    assert "documents" not in rbody
    assert "top_n" not in rbody
    assert (rkw.get("headers") or {}).get("Authorization") == "Bearer lab-cutover-token"
    for _, ebody, ekw in embed_calls:
        assert (ekw.get("headers") or {}).get("Authorization") == "Bearer lab-cutover-token"
        assert ebody.get("model") == "embed"
