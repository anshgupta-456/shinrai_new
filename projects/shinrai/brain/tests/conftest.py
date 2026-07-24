"""Shared fakes: a deterministic embed + a scriptable rerank (DI — no HTTP)."""
from __future__ import annotations

import hashlib

import numpy as np
import pytest
from fastapi.testclient import TestClient

from shinrai_gbrain.backends import EmbedUnavailable
from shinrai_gbrain.server import build_app
import shinrai_gbrain.server as _server

# The deterministic FakeEmbed below models similarity via a leading "tag:" token.
# The document-identity header (production default ON) prepends a "title ▸ section"
# line, which shifts that leading tag and defeats the fake's ordering trick. It is
# a fixture limitation, not a real regression (bge-m3 reads the whole passage), so
# the tag-based fixtures run with the header OFF. The ON path — header reaches the
# embed + BM25 input but never the stored/cited content — has dedicated coverage
# in test_identity_header.py (which re-enables it per-test).
_server.IDENTITY_HEADER_ENABLED = False

DIM = 64


def det_vec(text: str) -> np.ndarray:
    """Deterministic pseudo-embedding: texts sharing a leading tag token get
    correlated vectors (cosine ≈ 1 for identical tags), others ≈ orthogonal."""
    tag = text.split(":", 1)[0] if ":" in text else text
    seed = int.from_bytes(hashlib.sha256(tag.encode()).digest()[:8], "big")
    rng = np.random.default_rng(seed)
    v = rng.standard_normal(DIM).astype(np.float32)
    return v / np.linalg.norm(v)


class FakeEmbed:
    def __init__(self):
        self.fail = False
        self.calls = 0

    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
        self.calls += 1
        if self.fail:
            raise EmbedUnavailable("fake embed down")
        return np.vstack([det_vec(t) for t in texts])


class FakeRerank:
    def __init__(self):
        self.fail = False
        self.last = None
        self.reverse = False

    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        self.last = (query, list(documents), top_n)
        if self.fail:
            return None
        order = list(range(len(documents)))
        if self.reverse:
            order.reverse()
        return [(i, float(len(documents) - rank)) for rank, i in enumerate(order)][:top_n]


@pytest.fixture()
def fakes():
    return FakeEmbed(), FakeRerank()


@pytest.fixture()
def client(tmp_path, fakes):
    emb, rr = fakes
    app = build_app(embed=emb, rerank=rr, data_dir=str(tmp_path / "gbrain"))
    return TestClient(app)


NS = {"tenant_id": "tenant-a", "product": "corporate"}


def index_doc(client, doc_id="doc1", tenant="tenant-a", product="corporate", chunks=None, tables=None, title="Doc"):
    payload = {
        "tenant_id": tenant,
        "product": product,
        "document_id": doc_id,
        "title": title,
        "source_kind": "pdf",
        "chunks": chunks
        if chunks is not None
        else [
            {"index": 0, "content": "alpha: 議事録の決定事項です。", "char_start": 0, "char_end": 14, "page_start": 1, "page_end": 1},
            {"index": 1, "content": "beta: 予算は来期に持ち越します。", "char_start": 14, "char_end": 30, "page_start": 2, "page_end": 2},
        ],
    }
    if tables is not None:
        payload["tables"] = tables
    return client.post("/index", json=payload)
