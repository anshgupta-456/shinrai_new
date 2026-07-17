"""GBrain section schema + index/search (document-first RAG, Stage 4).

Covers: /index stores the heading tree + per-chunk section tags and /search
returns section_path/section_id; backward-compat (no sections → NULL tags,
identical behavior); the ADDITIVE MIGRATION of a pre-Stage-4 ns file (columns
grow, old rows read as NULL, no crash); the sections reader; delete clears
sections; separation still holds with sections present; and fail-soft parsing
of a malformed sections[].
"""
from __future__ import annotations

import sqlite3

from shinrai_gbrain.nsstore import NsStore, ns_key
from tests.conftest import index_doc

NS = {"tenant_id": "tenant-a", "product": "corporate"}

SECTIONS_DOC = {
    **NS,
    "document_id": "secdoc",
    "title": "規程",
    "chunks": [
        {"index": 0, "content": "第1条 目的 本規程の目的を定める。", "char_start": 0,
         "char_end": 18, "section_id": "s0", "section_path": "第1章 › 第1条 目的"},
        {"index": 1, "content": "第2条 適用 本規程の適用範囲を定める。", "char_start": 18,
         "char_end": 38, "section_id": "s1", "section_path": "第1章 › 第2条 適用"},
    ],
    "sections": [
        {"section_id": "root", "parent_id": None, "level": 1, "heading": "第1章",
         "section_path": "第1章", "char_start": 0, "char_end": 38, "page_start": 1, "page_end": 1},
        {"section_id": "s0", "parent_id": "root", "level": 2, "heading": "第1条 目的",
         "section_path": "第1章 › 第1条 目的", "char_start": 0, "char_end": 18},
        {"section_id": "s1", "parent_id": "root", "level": 2, "heading": "第2条 適用",
         "section_path": "第1章 › 第2条 適用", "char_start": 18, "char_end": 38},
    ],
}


def _search(client, query, **kw):
    return client.post("/search", json={**NS, "query": query, **kw}).json()


def test_index_stores_sections_and_search_returns_path(client):
    r = client.post("/index", json=SECTIONS_DOC)
    assert r.status_code == 200
    assert r.json()["sections_indexed"] == 3
    assert r.json()["chunks_indexed"] == 2

    res = _search(client, "本規程")["results"]
    by_idx = {c["chunk_index"]: c for c in res}
    assert by_idx[0]["section_id"] == "s0"
    assert by_idx[0]["section_path"] == "第1章 › 第1条 目的"
    assert by_idx[1]["section_id"] == "s1"
    assert by_idx[1]["section_path"] == "第1章 › 第2条 適用"


def test_backward_compat_docs_without_sections(client):
    """A producer that sends no sections still indexes; results carry the
    additive keys as null (identical behavior)."""
    r = index_doc(client, doc_id="plain")
    assert r.status_code == 200
    assert r.json()["sections_indexed"] == 0
    res = _search(client, "議事録")["results"]
    assert res
    assert all(c["section_id"] is None and c["section_path"] is None for c in res)


def test_additive_migration_on_preexisting_ns_file(tmp_path):
    """A pre-Stage-4 ns file (chunks WITHOUT section columns) opens cleanly:
    the migration ADD-COLUMNs section_id/section_path + the section index, and
    the old row reads back with NULL section — no crash, no reindex."""
    base = tmp_path / "gbrain"
    base.mkdir(parents=True)
    path = base / f"ns-{ns_key('tenant-a', 'corporate')}.db"
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE documents (document_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '',
            source_kind TEXT NOT NULL DEFAULT 'text', chunk_count INTEGER NOT NULL DEFAULT 0,
            indexed_at TEXT NOT NULL);
        CREATE TABLE chunks (id INTEGER PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE,
            document_id TEXT NOT NULL, chunk_index INTEGER NOT NULL, evidence_type TEXT NOT NULL,
            table_index INTEGER, content TEXT NOT NULL, wakati TEXT NOT NULL,
            char_start INTEGER DEFAULT 0, char_end INTEGER DEFAULT 0,
            page_start INTEGER DEFAULT 1, page_end INTEGER DEFAULT 1, bbox TEXT, emb BLOB);
        """
    )
    con.execute("INSERT INTO meta VALUES ('tenant_id','tenant-a')")
    con.execute("INSERT INTO meta VALUES ('product','corporate')")
    con.execute("INSERT INTO documents VALUES ('olddoc','Old','pdf',1,'2020-01-01T00:00:00Z')")
    con.execute(
        "INSERT INTO chunks (chunk_id, document_id, chunk_index, evidence_type, content, wakati)"
        " VALUES ('olddoc:chunk:0','olddoc',0,'chunk','古い本文です。','古い 本文')"
    )
    con.commit()
    con.close()

    store = NsStore("tenant-a", "corporate", base_dir=str(base))
    try:
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info(chunks)").fetchall()}
        assert "section_id" in cols and "section_path" in cols
        idx = {r[1] for r in store._conn.execute(
            "SELECT type, name FROM sqlite_master WHERE type='index'"
        ).fetchall()}
        assert "chunks_by_section" in idx
        # the old row survives and reads back with NULL section
        got = store.fetch_chunks([1])
        assert got[1].content == "古い本文です。"
        assert got[1].section_id is None and got[1].section_path is None
        # and it can now be re-indexed WITH sections in place
        assert store.sections_for_document("olddoc") == []
    finally:
        store.close()


def test_sections_for_document_reader(client, tmp_path):
    client.post("/index", json=SECTIONS_DOC)
    store = NsStore("tenant-a", "corporate", base_dir=str(tmp_path / "gbrain"))
    try:
        secs = store.sections_for_document("secdoc")
    finally:
        store.close()
    assert [s.section_id for s in secs] == ["root", "s0", "s1"]
    assert [s.parent_id for s in secs] == [None, "root", "root"]
    assert [s.level for s in secs] == [1, 2, 2]
    assert secs[0].page_start == 1 and secs[1].page_start is None


def test_delete_document_clears_sections(client, tmp_path):
    client.post("/index", json=SECTIONS_DOC)
    r = client.post("/documents/delete", json={**NS, "document_id": "secdoc"})
    assert r.status_code == 200
    store = NsStore("tenant-a", "corporate", base_dir=str(tmp_path / "gbrain"))
    try:
        assert store.sections_for_document("secdoc") == []
        assert store.stats()["documents"] == 0
    finally:
        store.close()


def test_reindex_replaces_sections(client, tmp_path):
    client.post("/index", json=SECTIONS_DOC)
    # re-index the SAME doc with a different, smaller tree
    client.post("/index", json={
        **NS, "document_id": "secdoc", "title": "規程",
        "chunks": [{"index": 0, "content": "新しい本文。", "section_id": "s0",
                    "section_path": "改訂"}],
        "sections": [{"section_id": "s0", "parent_id": None, "level": 1,
                      "heading": "改訂", "section_path": "改訂", "char_start": 0, "char_end": 6}],
    })
    store = NsStore("tenant-a", "corporate", base_dir=str(tmp_path / "gbrain"))
    try:
        secs = store.sections_for_document("secdoc")
    finally:
        store.close()
    assert [s.section_id for s in secs] == ["s0"]
    assert secs[0].section_path == "改訂"


def test_sections_stay_in_namespace(client):
    """Sections live in the ns-engraved file — a foreign ns never sees them."""
    assert client.post("/index", json=SECTIONS_DOC).status_code == 200
    other = client.post(
        "/search", json={"tenant_id": "tenant-b", "product": "corporate", "query": "本規程"}
    ).json()["results"]
    assert other == []
    cross_product = client.post(
        "/search", json={"tenant_id": "tenant-a", "product": "education", "query": "本規程"}
    ).json()["results"]
    assert cross_product == []


def test_malformed_sections_are_failsoft(client):
    # sections not a list → ignored, chunks still index
    r = client.post("/index", json={
        **NS, "document_id": "d1",
        "chunks": [{"index": 0, "content": "本文あり。"}],
        "sections": "not-a-list",
    })
    assert r.status_code == 200 and r.json()["sections_indexed"] == 0
    # a mix: only the well-formed entry survives
    r = client.post("/index", json={
        **NS, "document_id": "d2",
        "chunks": [{"index": 0, "content": "本文あり。"}],
        "sections": [42, {"no_id": 1}, {"section_id": "  "},
                     {"section_id": "s0", "section_path": "章", "level": 1}],
    })
    assert r.status_code == 200 and r.json()["sections_indexed"] == 1
