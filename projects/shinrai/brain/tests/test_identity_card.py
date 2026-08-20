"""Document identity card + persisted retrieval_text (Stage 1 + Stage 4).

A body-only chunk whose cited content never names the issuer must still
BM25-match a company-named query, because retrieval_text carries the card.
Stored / returned / cited content stays the bare body (TRUST).
"""
from __future__ import annotations

import hashlib
import sqlite3

import numpy as np
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.nsstore import ChunkRow, NsStore, ns_key
from shinrai_gbrain.server import _index_text, build_app


NS = {"tenant_id": "tenant-a", "product": "corporate"}
BODY = "Cash from operations was 340.1 million USD."
IDENTITY = {
    "doc_type": "report",
    "issuer": "VanArsdel Ltd.",
    "period": {"fy": 2023, "quarter": "Q2"},
    "title_text": "Investor Relations Pack",
    "lang": "en",
    "confidence": 0.88,
    "source": "deterministic",
}


def _row(content: str = BODY, section_path: str | None = "Cash Flow Statement") -> ChunkRow:
    return ChunkRow(
        chunk_id="c", document_id="d", title="", chunk_index=0,
        evidence_type="chunk", table_index=None, content=content,
        char_start=0, char_end=len(content), page_start=7, page_end=7,
        bbox=None, section_id="s1", section_path=section_path,
    )


class SpyEmbed:
    def __init__(self):
        self.seen: list[str] = []
        self.fail = False

    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
        if self.fail:
            from shinrai_gbrain.backends import EmbedUnavailable
            raise EmbedUnavailable("spy embed down")
        self.seen.extend(texts)
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
            v = np.random.default_rng(seed).standard_normal(16).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)


class SpyRerank:
    def __init__(self):
        self.docs: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        self.docs = list(documents)
        return None


def test_index_text_uses_identity_card_not_filename(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row()
    txt = _index_text("text_report_064.txt", row, IDENTITY)
    header, body = txt.split("\n", 1)
    assert "VanArsdel Ltd." in header
    assert "Investor Relations Pack" in header
    assert "FY2023" in header
    assert "Q2" in header
    assert "Cash Flow Statement" in header
    assert "text_report_064" not in header
    assert body == BODY
    assert row.content == BODY


def test_stored_retrieval_text_is_reused_when_present(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row()
    row.retrieval_text = "cached header\n" + BODY
    assert _index_text("ignored.txt", row, IDENTITY) == "cached header\n" + BODY


def test_body_chunk_bm25_matches_issuer_content_stays_clean(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    spy = SpyEmbed()
    rr = SpyRerank()
    client = TestClient(build_app(embed=spy, rerank=rr, data_dir=str(tmp_path / "gb")))
    r = client.post("/index", json={
        **NS, "document_id": "rep64", "title": "text_report_064.txt",
        "identity": IDENTITY,
        "chunks": [{
            "index": 0, "content": BODY,
            "primary_content": BODY,
            "char_start": 0, "char_end": len(BODY),
            "page_start": 7, "page_end": 7,
            "section_path": "Cash Flow Statement",
        }],
    })
    assert r.status_code == 200
    assert any("VanArsdel Ltd." in t and BODY in t for t in spy.seen)
    spy.fail = True
    body = client.post("/search", json={**NS, "query": "VanArsdel"}).json()
    assert body["dense_used"] is False
    assert body["results"], "issuer must match via retrieval_text BM25 shadow"
    hit = body["results"][0]
    assert hit["content"] == BODY
    assert "VanArsdel" not in hit["content"]
    assert hit["identity"]["issuer"] == "VanArsdel Ltd."
    assert hit["primary_content"] == BODY
    assert "retrieval_text" not in hit
    assert rr.docs and "VanArsdel Ltd." in rr.docs[0]
    assert BODY in rr.docs[0]


def test_pre_retrieval_ns_file_migrates_and_falls_back(tmp_path):
    """A file that predates retrieval_text / documents.identity opens cleanly."""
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
            page_start INTEGER DEFAULT 1, page_end INTEGER DEFAULT 1, bbox TEXT,
            section_id TEXT, section_path TEXT, emb BLOB);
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
        chunk_cols = {r[1] for r in store._conn.execute("PRAGMA table_info(chunks)").fetchall()}
        doc_cols = {r[1] for r in store._conn.execute("PRAGMA table_info(documents)").fetchall()}
        assert "retrieval_text" in chunk_cols
        assert "primary_content" in chunk_cols
        assert "meta" in chunk_cols
        assert "identity" in doc_cols
        assert "quality" in doc_cols
        got = store.fetch_chunks([1])[1]
        assert got.content == "古い本文です。"
        assert got.retrieval_text is None
        assert got.primary_content is None
        assert got.identity is None
    finally:
        store.close()


def test_malformed_identity_is_failsoft(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    client = TestClient(build_app(embed=SpyEmbed(), rerank=SpyRerank(), data_dir=str(tmp_path / "gb")))
    r = client.post("/index", json={
        **NS, "document_id": "d1", "title": "Doc",
        "identity": "not-an-object",
        "chunks": [{"index": 0, "content": BODY}],
    })
    assert r.status_code == 200
    hits = client.post("/search", json={**NS, "query": "operations"}).json()["results"]
    assert hits and hits[0]["identity"] is None
