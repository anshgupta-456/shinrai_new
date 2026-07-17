"""Retrieval behavior: BM25 (Sudachi JA), dense, RRF, rerank, doc-scope."""
from tests.conftest import index_doc


def search(client, query, **kw):
    body = {"tenant_id": "tenant-a", "product": "corporate", "query": query}
    body.update(kw)
    return client.post("/search", json=body)


def test_ja_bm25_finds_normalized_terms(client, fakes):
    emb, _ = fakes
    index_doc(client)
    emb.fail = True  # force the BM25-only lane → proves FTS5+Sudachi alone works
    r = search(client, "議事録はどこ?")
    body = r.json()
    assert r.status_code == 200
    assert body["dense_used"] is False
    assert body["results"], "BM25 lane must find the 議事録 chunk"
    assert "議事録" in body["results"][0]["content"]


def test_dense_lane_ranks_tagged_chunk_first(client, fakes):
    _, rr = fakes
    rr.fail = True  # isolate RRF order (no rerank reordering)
    index_doc(client)
    # query embeds to the SAME deterministic vector as the "alpha:" chunk
    r = search(client, "alpha: 何が決まった?")
    body = r.json()
    assert body["dense_used"] is True and body["rerank_used"] is False
    assert body["results"][0]["content"].startswith("alpha:")


def test_rerank_reorders_and_flags(client, fakes):
    _, rr = fakes
    rr.reverse = True
    index_doc(client)
    r = search(client, "alpha: 何が決まった?")
    body = r.json()
    assert body["rerank_used"] is True
    # reranker reversed the RRF order → alpha is no longer first
    assert not body["results"][0]["content"].startswith("alpha:")
    # rerank got the fused candidates and asked for top_k
    assert rr.last is not None and rr.last[2] == 8


def test_doc_scoped_search(client):
    index_doc(client, doc_id="d1")
    index_doc(
        client,
        doc_id="d2",
        chunks=[{"index": 0, "content": "alpha: 別文書の議事録です。"}],
    )
    r = search(client, "議事録", document_id="d2")
    body = r.json()
    assert body["results"]
    assert all(c["document_id"] == "d2" for c in body["results"])


def test_metadata_scope_requires_every_factory_fence(client):
    assert client.post(
        "/index",
        json={
            "tenant_id": "factory-client", "product": "factory", "document_id": "case-a",
            "title": "A", "metadata": {"client_id": "client-a", "project_id": "project-a", "case_id": "case-a"},
            "chunks": [{"index": 0, "content": "共通語: client A only evidence"}],
        },
    ).status_code == 200
    assert client.post(
        "/index",
        json={
            "tenant_id": "factory-client", "product": "factory", "document_id": "case-b",
            "title": "B", "metadata": {"client_id": "client-b", "project_id": "project-b", "case_id": "case-b"},
            "chunks": [{"index": 0, "content": "共通語: client B only evidence"}],
        },
    ).status_code == 200
    scoped = client.post(
        "/search",
        json={"tenant_id": "factory-client", "product": "factory", "query": "共通語", "metadata": {"client_id": "client-a", "project_id": "project-a", "case_id": "case-a"}},
    )
    assert scoped.status_code == 200
    assert scoped.json()["results"] and all("client A" in item["content"] for item in scoped.json()["results"])
    denied = client.post(
        "/search",
        json={"tenant_id": "factory-client", "product": "factory", "query": "共通語", "metadata": {"client_id": "client-a", "project_id": "project-b", "case_id": "case-a"}},
    )
    assert denied.status_code == 200 and denied.json()["results"] == []

    for incomplete in (
        {},
        {"client_id": "client-a"},
        {"client_id": "client-a", "project_id": "project-a"},
    ):
        rejected = client.post(
            "/search",
            json={
                "tenant_id": "factory-client",
                "product": "factory",
                "query": "共通語",
                "metadata": incomplete,
            },
        )
        assert rejected.status_code == 422


def test_tables_index_as_table_evidence(client):
    index_doc(
        client,
        doc_id="dt",
        tables=[
            {
                "table_index": 0,
                "page_number": 3,
                "bbox": [10.0, 20.0, 200.0, 120.0],
                "markdown": "| 項目 | 金額 |\n| 売上高 | 1,591,600 |",
                "raw_text": "売上高 1591600",
            }
        ],
    )
    r = search(client, "売上高の金額")
    hits = [c for c in r.json()["results"] if c["evidence_type"] == "table"]
    assert hits
    t = hits[0]
    assert t["table_index"] == 0
    assert t["page_start"] == 3 and t["page_end"] == 3
    assert t["bbox"] == [10.0, 20.0, 200.0, 120.0]
    assert t["chunk_id"].endswith(":table:0")


def test_citation_fields_complete(client):
    index_doc(client, title="月次報告")
    r = search(client, "議事録")
    c = r.json()["results"][0]
    for key in (
        "chunk_id", "document_id", "title", "chunk_index", "content",
        "char_start", "char_end", "page_start", "page_end",
        "evidence_type", "table_index", "bbox", "score",
    ):
        assert key in c
    assert c["title"] == "月次報告"
    assert c["document_id"] == "doc1"


def test_top_k_respected(client):
    chunks = [{"index": i, "content": f"alpha: 共通の話題 その{i}"} for i in range(12)]
    index_doc(client, doc_id="many", chunks=chunks)
    r = search(client, "共通の話題", top_k=3)
    assert len(r.json()["results"]) == 3


def test_empty_ns_and_no_token_query(client):
    assert search(client, "なにもない").json()["results"] == []
    index_doc(client)
    # whitespace-only → 422 (require_query), symbols-only → no tokens → empty BM25
    assert client.post(
        "/search", json={"tenant_id": "tenant-a", "product": "corporate", "query": "   "}
    ).status_code == 422


def test_fts_injection_is_inert(client):
    index_doc(client)
    # FTS5 syntax in the query must parse as literals, never operators/columns
    for q in ('wakati: NEAR(a b)', '"unclosed', "x OR rowid:1", "col:val*"):
        r = search(client, q)
        assert r.status_code == 200, q


def test_chunk_anchors_survive_index_and_search(client):
    """P9: chunks carry page_number+bbox (the citation-rect primitive) —
    the chunk lane must store them like the tables lane always has."""
    client.post(
        "/index",
        json={
            "tenant_id": "tenant-a",
            "product": "corporate",
            "document_id": "anchored-doc",
            "title": "anchored",
            "chunks": [
                {
                    "index": 0,
                    "content": "アンカー付きチャンクのテスト本文です。座標を保持します。",
                    "char_start": 0,
                    "char_end": 30,
                    "page_number": 7,
                    "bbox": [10.5, 20.5, 300.0, 40.25],
                },
                {
                    "index": 1,
                    "content": "従来形式（page_start/page_end のみ）も引き続き有効です。",
                    "char_start": 30,
                    "char_end": 60,
                    "page_start": 2,
                    "page_end": 3,
                },
            ],
        },
    )
    r = search(client, "アンカー付きチャンク 座標")
    rows = {x["chunk_index"]: x for x in r.json()["results"]}
    assert rows[0]["page_start"] == 7 and rows[0]["page_end"] == 7
    assert rows[0]["bbox"] == [10.5, 20.5, 300.0, 40.25]
    assert rows[1]["page_start"] == 2 and rows[1]["page_end"] == 3
    assert rows[1]["bbox"] is None
