"""Honest-skip / honest-fail semantics (GBRAIN-PLAN §0) + lifecycle."""
from tests.conftest import index_doc


def search(client, query="議事録", **kw):
    body = {"tenant_id": "tenant-a", "product": "corporate", "query": query}
    body.update(kw)
    return client.post("/search", json=body)


def test_embed_down_at_index_is_503_and_store_untouched(client, fakes):
    emb, _ = fakes
    emb.fail = True
    r = index_doc(client)
    assert r.status_code == 503
    emb.fail = False
    assert search(client).json()["results"] == []  # nothing half-indexed


def test_embed_down_at_query_degrades_to_bm25(client, fakes):
    emb, _ = fakes
    index_doc(client)
    emb.fail = True
    body = search(client).json()
    assert body["dense_used"] is False
    assert body["results"]  # BM25 still serves


def test_rerank_down_keeps_rrf_order(client, fakes):
    _, rr = fakes
    index_doc(client)
    rr.fail = True
    body = search(client).json()
    assert body["rerank_used"] is False
    assert body["results"]


def test_reindex_replaces_not_duplicates(client):
    index_doc(client)
    index_doc(client, chunks=[{"index": 0, "content": "alpha: 改訂版の議事録です。"}])
    results = search(client).json()["results"]
    assert all("改訂版" in c["content"] or "議事録" not in c["content"] for c in results)
    ids = [c["chunk_id"] for c in results]
    assert len(ids) == len(set(ids))
    assert not any(c["chunk_id"] == "doc1:chunk:1" for c in results)  # old row gone


def test_delete_document_removes_all_lanes(client, fakes):
    emb, _ = fakes
    index_doc(client)
    r = client.post(
        "/documents/delete",
        json={"tenant_id": "tenant-a", "product": "corporate", "document_id": "doc1"},
    )
    assert r.status_code == 200 and r.json()["removed"] == 1
    assert search(client).json()["results"] == []          # dense+rerank path
    emb.fail = True
    assert search(client).json()["results"] == []          # pure BM25/FTS path


def test_malformed_payloads_422(client):
    base = {"tenant_id": "t", "product": "corporate", "document_id": "d", "title": "x"}
    for chunks in (None, "notalist", [{"index": "0", "content": "x"}], [{"index": 0, "content": ""}], []):
        r = client.post("/index", json={**base, "chunks": chunks})
        assert r.status_code == 422, repr(chunks)
    assert client.post("/index", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 422
