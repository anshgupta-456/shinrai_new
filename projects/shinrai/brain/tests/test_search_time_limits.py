"""A search fits inside the caller's wait, so a busy model box still gets an answer.

Measured 2026-11-06 under load (corporate_rag_result.md, round 3): Core gives a Brain search 30 s, but a search here waited up to
60 s for the box to embed the question and up to 30 s for the reranker. When the box was busy the reranker took its full 30 s, Core
hung up first, and the turn was grounded on NOTHING ("I don't have access to your inbox") — although this server would have answered
a moment later from keyword + vector order, which is exactly the honest degrade it is built for. A search (and a memory recall) now
gives the box its own short waits: SHINRAI_GBRAIN_SEARCH_EMBED_TIMEOUT_S (default 8 s; ~50 ms warm) and
SHINRAI_GBRAIN_SEARCH_RERANK_TIMEOUT_S (default 12 s; ~1 s warm for 50 passages). Indexing keeps the long waits: a document is not
waiting for a person, and failing it costs a retry.

The integration tests run the REAL EmbedClient/RerankClient against loopback servers that answer slowly, so the waits are real HTTP
waits, not a fake's flag.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from shinrai_gbrain import backends
from shinrai_gbrain.backends import (
    EMBED_TIMEOUT_S,
    RERANK_TIMEOUT_S,
    EmbedClient,
    EmbedUnavailable,
    RerankClient,
    search_embed_timeout_s,
    search_rerank_timeout_s,
)
from shinrai_gbrain.server import build_app
from tests.test_backends_unit import FakeClient, FakeResponse, embed_payload, install_client

NS = {"tenant_id": "tenant-a", "product": "corporate"}
DIM = 16


# ── a slow model box on loopback ─────────────────────────────────────────────────────────────────────────────────────────────────────
class _Box:
    def __init__(self):
        self.embed_delay = 0.0
        self.rerank_delay = 0.0
        box = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                if self.path == "/v1/embeddings":
                    time.sleep(box.embed_delay)
                    out = {"data": [{"embedding": _vec(t)} for t in body.get("input", [])]}
                elif self.path == "/v1/rerank":
                    time.sleep(box.rerank_delay)
                    docs = body.get("documents", [])
                    out = {"results": [{"index": i, "relevance_score": 1.0 - i / 100} for i in range(len(docs))]}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                data = json.dumps(out).encode()
                try:
                    self.send_response(200)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:  # the caller gave up first, which is the point
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _vec(text: str) -> list[float]:
    seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")
    v = np.random.default_rng(seed).standard_normal(DIM)
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture()
def box():
    b = _Box()
    yield b
    b.close()


@pytest.fixture()
def api(tmp_path, box, monkeypatch):
    monkeypatch.setenv("SHINRAI_GBRAIN_SEARCH_EMBED_TIMEOUT_S", "0.5")
    monkeypatch.setenv("SHINRAI_GBRAIN_SEARCH_RERANK_TIMEOUT_S", "0.5")
    app = build_app(embed=EmbedClient(box.url, backend="openai"), rerank=RerankClient(box.url, backend="openai"), data_dir=str(tmp_path / "gbrain"))
    return TestClient(app)


def _index(api):
    return api.post("/index", json={**NS, "document_id": "doc1", "title": "Ride forms", "source_kind": "txt", "chunks": [
        {"index": 0, "content": "Stephanie, I was not able to open or view the MS150.pdf file.", "char_start": 0, "char_end": 60, "page_start": 1, "page_end": 1},
        {"index": 1, "content": "Tour De Cypress registration deadline is Thursday, March 22.", "char_start": 60, "char_end": 120, "page_start": 1, "page_end": 1},
    ]})


# ── the search itself ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_busy_box_still_gets_a_keyword_answer_within_the_search_limits(api, box):
    assert _index(api).status_code == 200
    box.embed_delay = box.rerank_delay = 3.0  # each step alone longer than both limits together
    t0 = time.monotonic()
    r = api.post("/search", json={**NS, "query": "MS150.pdf open view"})
    took = time.monotonic() - t0
    assert r.status_code == 200
    body = r.json()
    assert took < 2.5, f"search waited {took:.1f} s for a busy box"
    assert body["dense_used"] is False and body["rerank_used"] is False
    assert body["results"] and "MS150" in body["results"][0]["content"]


def test_a_quick_box_is_used_in_full(api, box):
    assert _index(api).status_code == 200
    body = api.post("/search", json={**NS, "query": "MS150.pdf open view"}).json()
    assert body["dense_used"] is True and body["rerank_used"] is True


def test_indexing_keeps_its_long_wait(api, box):
    box.embed_delay = 1.5  # three times the search limit
    assert _index(api).status_code == 200


def test_a_memory_recall_has_the_same_limits(api, box):
    assert api.post("/memory/remember", json={**NS, "facts": [{"content": "The MS150 forms go to Amelia Alder.", "source_ref": "chat:c1"}]}).status_code == 200
    box.embed_delay = box.rerank_delay = 3.0
    t0 = time.monotonic()
    r = api.post("/memory/recall", json={**NS, "query": "MS150 forms"})
    assert r.status_code == 200
    assert time.monotonic() - t0 < 2.5
    assert r.json()["dense_used"] is False


def test_a_slow_search_says_where_its_time_went(api, box, monkeypatch, caplog):
    assert _index(api).status_code == 200
    monkeypatch.setenv("SHINRAI_GBRAIN_SLOW_SEARCH_LOG_S", "0.2")
    box.embed_delay = box.rerank_delay = 3.0
    with caplog.at_level(logging.WARNING, logger="shinrai-gbrain"):
        api.post("/search", json={**NS, "query": "MS150.pdf open view"})
    line = next((r.getMessage() for r in caplog.records if "slow search" in r.getMessage()), "")
    assert "embed" in line and "rerank" in line and "gave up" in line, line


# ── the clients ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_with_timeout_is_a_copy_with_the_shorter_wait(monkeypatch):
    install_client(monkeypatch, responses=[FakeResponse(json_data=embed_payload([[1.0]])), FakeResponse(json_data=embed_payload([[1.0]]))])
    long = EmbedClient("http://e")
    long.with_timeout(5.0).embed(["x"])
    long.embed(["x"])
    assert [c["timeout"] for c in FakeClient.construct_calls] == [5.0, EMBED_TIMEOUT_S]

    install_client(monkeypatch, responses=[FakeResponse(json_data={"results": [{"index": 0, "relevance_score": 1.0}]})] * 2)
    rr = RerankClient("http://r")
    rr.with_timeout(7.0).rerank("q", ["d"], 1)
    rr.rerank("q", ["d"], 1)
    assert [c["timeout"] for c in FakeClient.construct_calls] == [7.0, RERANK_TIMEOUT_S]


def test_spark_retries_stop_at_the_search_limit(monkeypatch):
    """Spark retries a timed-out call up to 8 times with growing pauses: fine for indexing, never for a person waiting."""
    monkeypatch.setattr(backends, "_SPARK_RETRIEVAL_RETRY_BACKOFF_S", 0.3)
    seen: list = []
    install_client(monkeypatch, responses=[httpx.ReadTimeout("slow")] * 8, capture=seen)
    t0 = time.monotonic()
    with pytest.raises(EmbedUnavailable):
        EmbedClient("http://s", backend="spark").with_timeout(0.5).embed(["x"])
    assert time.monotonic() - t0 < 1.5
    posts = seen[0].post_kwargs
    assert len(posts) <= 2, f"{len(posts)} attempts"
    assert all(0 < kw["timeout"] <= 0.5 for kw in posts), posts

    seen.clear()
    install_client(monkeypatch, responses=[httpx.ReadTimeout("slow")] * 8, capture=seen)
    t0 = time.monotonic()
    assert RerankClient("http://s", backend="spark").with_timeout(0.5).rerank("q", ["d"], 1) is None
    assert time.monotonic() - t0 < 1.5 and len(seen[0].post_kwargs) <= 2


def test_spark_indexing_keeps_its_retries(monkeypatch):
    monkeypatch.setattr(backends, "_SPARK_RETRIEVAL_RETRY_BACKOFF_S", 0.0)
    seen: list = []
    install_client(monkeypatch, responses=[httpx.ReadTimeout("slow")] * 3 + [FakeResponse(json_data={"embeddings": [[1.0, 0.0]]})], capture=seen)
    out = EmbedClient("http://s", backend="spark").embed(["x"])
    assert out.shape == (1, 2) and len(seen[0].post_kwargs) == 4


# ── the settings ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw, embed_s, rerank_s",
    [
        (None, 8.0, 12.0),
        ("3", 3.0, 3.0),
        ("0.25", 0.25, 0.25),
        ("0", 8.0, 12.0),
        ("-2", 8.0, 12.0),
        ("soon", 8.0, 12.0),
        ("999", EMBED_TIMEOUT_S, RERANK_TIMEOUT_S),  # never longer than indexing's own wait
    ],
)
def test_search_limits_are_read_when_used(monkeypatch, raw, embed_s, rerank_s):
    for name in ("SHINRAI_GBRAIN_SEARCH_EMBED_TIMEOUT_S", "SHINRAI_GBRAIN_SEARCH_RERANK_TIMEOUT_S"):
        if raw is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, raw)
    assert search_embed_timeout_s() == embed_s
    assert search_rerank_timeout_s() == rerank_s


def test_the_defaults_fit_inside_cores_wait():
    """Core's SHINRAI_BRAIN_SEARCH_TIMEOUT_MS is 30 s on the laptop plane: both waits together must leave room for the rest."""
    assert backends.SEARCH_EMBED_TIMEOUT_S + backends.SEARCH_RERANK_TIMEOUT_S <= 22.0
