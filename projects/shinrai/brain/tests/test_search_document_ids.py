"""/search ``document_ids`` — search inside a set of documents (a Corporate project's mail, files, transcripts).

Pinned: only the listed documents can be hit; an absent list is the whole namespace (unchanged); the list cannot be
combined with ``document_id``; an empty list, a non-list, an invalid id or a list longer than MAX_SEARCH_DOC_IDS is
refused (422) instead of being trimmed; the store's own cap is not lower than what /search accepts.
"""
from __future__ import annotations

import hashlib

import numpy as np
from fastapi.testclient import TestClient

from shinrai_gbrain import nsstore
from shinrai_gbrain.nsstore import MAX_SEARCH_DOC_IDS
from shinrai_gbrain.server import build_app

NS = {"tenant_id": "tenant-a", "product": "corporate"}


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


def _client(tmp_path):
    client = TestClient(build_app(embed=SpyEmbed(), rerank=PreserveRerank(), data_dir=str(tmp_path / "gb")))
    for doc in ["orion-mail", "orion-deck", "unrelated-1", "unrelated-2"]:
        r = client.post(
            "/index",
            json={**NS, "document_id": doc, "title": doc, "chunks": [{"index": 0, "content": f"orion budget review notes {doc}"}]},
        )
        assert r.status_code == 200
    return client


def test_only_the_listed_documents_are_searched(tmp_path):
    client = _client(tmp_path)
    r = client.post("/search", json={**NS, "query": "orion budget", "top_k": 10, "document_ids": ["orion-mail", "orion-deck"]})
    assert r.status_code == 200
    docs = {h["document_id"] for h in r.json()["results"]}
    assert docs == {"orion-mail", "orion-deck"}


def test_no_list_is_the_whole_namespace(tmp_path):
    client = _client(tmp_path)
    docs = {h["document_id"] for h in client.post("/search", json={**NS, "query": "orion budget", "top_k": 10}).json()["results"]}
    assert docs == {"orion-mail", "orion-deck", "unrelated-1", "unrelated-2"}


def test_a_list_unknown_to_the_namespace_finds_nothing(tmp_path):
    client = _client(tmp_path)
    r = client.post("/search", json={**NS, "query": "orion budget", "document_ids": ["not-here"]})
    assert r.status_code == 200
    assert r.json()["results"] == []


def test_refused_rather_than_trimmed(tmp_path):
    client = _client(tmp_path)
    too_many = [f"d{i}" for i in range(MAX_SEARCH_DOC_IDS + 1)]
    for bad in ([], "orion-mail", too_many, ["ok", ""], ["ok", "bad\u0007id"]):
        r = client.post("/search", json={**NS, "query": "orion", "document_ids": bad})
        assert r.status_code == 422, bad
    r = client.post("/search", json={**NS, "query": "orion", "document_id": "orion-mail", "document_ids": ["orion-deck"]})
    assert r.status_code == 422
    exactly = [f"d{i}" for i in range(MAX_SEARCH_DOC_IDS)]
    assert client.post("/search", json={**NS, "query": "orion", "document_ids": exactly}).status_code == 200


def test_the_store_cap_is_not_lower_than_what_search_accepts():
    assert nsstore._DOC_IDS_MAX >= MAX_SEARCH_DOC_IDS
