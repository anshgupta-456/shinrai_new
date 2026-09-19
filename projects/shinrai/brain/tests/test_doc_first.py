"""Stage 6.2 — optional document-then-chunk retrieval.

Flat chunk retrieval lets 8 chunks from 8 documents fill top_k. Doc-first
scores documents (top-3 chunk scores + Stage 6.1 identity match), keeps
top-N, then retrieves chunks restricted to those documents.

Default OFF (``SHINRAI_BRAIN_DOC_FIRST=1`` to enable). An explicit
``document_id`` on /search already scopes the query — that path is unchanged.
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from shinrai_gbrain.query_meta import select_top_documents
from shinrai_gbrain.server import build_app


QUERY = "How much cash from operations did VanArsdel Ltd. report in FY2023 Q2?"
NS = {"tenant_id": "tenant-a", "product": "corporate"}


def _chunk(doc: str, identity=None):
    return SimpleNamespace(document_id=doc, identity=identity, meta=None)


# ─────────────────────────── select_top_documents ───────────────────────────
def test_select_aggregates_top_three_chunk_scores():
    chunks = {
        1: _chunk("a"),
        2: _chunk("a"),
        3: _chunk("a"),
        4: _chunk("a"),
        5: _chunk("b"),
        6: _chunk("b"),
    }
    # a: 1.0+0.9+0.8 = 2.7 (drops 0.1); b: 2.0+0.5 = 2.5
    ordered = [
        (1, 1.0),
        (5, 2.0),
        (2, 0.9),
        (3, 0.8),
        (6, 0.5),
        (4, 0.1),
    ]
    assert select_top_documents(ordered, chunks, "generic query", n=1) == ["a"]


def test_select_identity_match_breaks_near_ties():
    chunks = {
        1: _chunk(
            "va",
            {
                "issuer": "VanArsdel Ltd.",
                "period": {"fy": 2023, "quarter": "Q2"},
            },
        ),
        2: _chunk("other"),
    }
    # other slightly ahead on raw RRF; identity boost must promote VanArsdel
    ordered = [(2, 1.00), (1, 0.95)]
    assert select_top_documents(ordered, chunks, QUERY, n=1) == ["va"]


def test_select_respects_n_and_empty_input():
    chunks = {i: _chunk(f"d{i}") for i in range(5)}
    ordered = [(i, 1.0 - i * 0.01) for i in range(5)]
    assert select_top_documents(ordered, chunks, "q", n=3) == ["d0", "d1", "d2"]
    assert select_top_documents([], {}, "q", n=3) == []


# ─────────────────────────── /search e2e ────────────────────────────────────
class SpyEmbed:
    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
            v = np.random.default_rng(seed).standard_normal(16).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)


class PreserveRerank:
    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        n = len(documents)
        return [(i, float(n - i)) for i in range(min(n, top_n))]


def _index_cash(client, doc_id: str, issuer: str, fy: int, quarter: str, amount: str):
    r = client.post("/index", json={
        **NS,
        "document_id": doc_id,
        "title": f"{doc_id}.txt",
        "identity": {
            "issuer": issuer,
            "period": {"fy": fy, "quarter": quarter},
            "lang": "en",
        },
        "chunks": [{
            "index": 0,
            "content": f"cash from operations {amount} unique-{doc_id}",
        }],
    })
    assert r.status_code == 200


def _four_cash_docs(client):
    _index_cash(client, "vanarsdel", "VanArsdel Ltd.", 2023, "Q2", "340.1")
    _index_cash(client, "northwind", "Northwind Ltd.", 2023, "Q2", "200.0")
    _index_cash(client, "contoso", "Contoso Ltd.", 2022, "Q1", "100.0")
    _index_cash(client, "fabrikam", "Fabrikam Ltd.", 2021, "Q4", "50.0")


def test_search_default_off_returns_more_than_two_docs(tmp_path):
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=PreserveRerank(), data_dir=str(tmp_path / "gb"))
    )
    _four_cash_docs(client)
    hits = client.post("/search", json={**NS, "query": QUERY, "top_k": 8}).json()["results"]
    docs = {h["document_id"] for h in hits}
    assert len(docs) > 2


def test_search_doc_first_keeps_top_n_and_the_matching_issuer(monkeypatch, tmp_path):
    monkeypatch.setenv("SHINRAI_BRAIN_DOC_FIRST", "1")
    monkeypatch.setenv("SHINRAI_GBRAIN_DOC_FIRST_N", "2")
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=PreserveRerank(), data_dir=str(tmp_path / "gb"))
    )
    _four_cash_docs(client)
    hits = client.post("/search", json={**NS, "query": QUERY, "top_k": 8}).json()["results"]
    docs = [h["document_id"] for h in hits]
    assert len(set(docs)) <= 2
    assert "vanarsdel" in set(docs)


def test_search_explicit_document_id_ignores_doc_first(monkeypatch, tmp_path):
    monkeypatch.setenv("SHINRAI_BRAIN_DOC_FIRST", "1")
    monkeypatch.setenv("SHINRAI_GBRAIN_DOC_FIRST_N", "2")
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=PreserveRerank(), data_dir=str(tmp_path / "gb"))
    )
    _four_cash_docs(client)
    hits = client.post(
        "/search",
        json={**NS, "query": QUERY, "document_id": "contoso", "top_k": 8},
    ).json()["results"]
    assert hits
    assert all(h["document_id"] == "contoso" for h in hits)
