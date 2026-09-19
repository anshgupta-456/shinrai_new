"""Document-identity header (server._index_text): the retrieval signal that
distinguishes chunks from near-identical documents (the measured root cause of
the low recall — 100 near-identical reports embedding to near-identical vectors).

TRUST guarantee under test: the header reaches the EMBED input AND the BM25
(Sudachi) shadow, but the stored / returned / cited ``content`` stays clean —
the header is never shown or cited.
"""
from __future__ import annotations

import hashlib

import numpy as np
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.server import _index_text, build_app
from shinrai_gbrain.nsstore import ChunkRow


def _row(content: str, section_path: str | None = None) -> ChunkRow:
    return ChunkRow(
        chunk_id="c", document_id="d", title="", chunk_index=0,
        evidence_type="chunk", table_index=None, content=content,
        char_start=0, char_end=len(content), page_start=1, page_end=1,
        bbox=None, section_id=None, section_path=section_path,
    )


class SpyEmbed:
    """Records every text handed to embed(); toggle ``fail`` to isolate BM25."""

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


class NullRerank:
    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        return None


# ─────────────────────────── _index_text unit ───────────────────────────────
def test_prepends_title_and_section(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row("Total employees: 610.", section_path="Financials ▸ Headcount")
    txt = _index_text("Northwind Q3 FY2024", row)
    assert txt == "Northwind Q3 FY2024 ▸ Financials ▸ Headcount\nTotal employees: 610."
    assert row.content == "Total employees: 610."  # the row object is untouched


def test_disabled_returns_bare_content(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", False)
    assert _index_text("Northwind", _row("Total employees: 610.")) == "Total employees: 610."


def test_no_title_no_section_is_bare(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    assert _index_text("", _row("bare content")) == "bare content"


def test_header_is_length_capped(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row("body", section_path="x" * 500)
    txt = _index_text("t" * 500, row)
    header = txt.split("\n", 1)[0]
    assert len(header) <= server._IDENTITY_HEADER_MAX
    assert txt.endswith("\nbody")


# ─────────────────────────── integration ────────────────────────────────────
def test_header_reaches_embed_but_content_stays_clean(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    spy = SpyEmbed()
    client = TestClient(build_app(embed=spy, rerank=NullRerank(), data_dir=str(tmp_path / "gb")))
    r = client.post("/index", json={
        "tenant_id": "tenant-a", "product": "corporate", "document_id": "rep42",
        "title": "text_report_042",
        "chunks": [{
            "index": 0, "content": "The company had 610 employees.",
            "char_start": 0, "char_end": 30, "page_start": 1, "page_end": 1,
            "section_path": "Overview",
        }],
    })
    assert r.status_code == 200
    # the embedded text carries the identity header …
    assert any(t.startswith("text_report_042 ▸ Overview\n") for t in spy.seen)
    # … but the STORED/returned content is clean (no header → no citation leak)
    hits = client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "employees",
    }).json()["results"]
    assert hits and hits[0]["content"] == "The company had 610 employees."
    assert "text_report_042" not in hits[0]["content"]


def test_title_token_is_bm25_searchable(monkeypatch, tmp_path):
    """The header enters the BM25 shadow too, so the document title becomes a
    lexical disambiguator across otherwise-identical chunks."""
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    spy = SpyEmbed()
    client = TestClient(build_app(embed=spy, rerank=NullRerank(), data_dir=str(tmp_path / "gb")))
    for doc, title in (("d1", "Northwind"), ("d2", "Contoso")):
        client.post("/index", json={
            "tenant_id": "tenant-a", "product": "corporate", "document_id": doc,
            "title": title,
            "chunks": [{
                "index": 0, "content": "Total employees reported this period.",
                "char_start": 0, "char_end": 36, "page_start": 1, "page_end": 1,
            }],
        })
    spy.fail = True  # BM25-only lane → the ONLY signal separating d1/d2 is the title
    body = client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "Northwind",
    }).json()
    assert body["dense_used"] is False
    docs = {h["document_id"] for h in body["results"]}
    assert "d1" in docs and "d2" not in docs
    # content still clean — the title matched via the shadow, not the body text
    assert all("Northwind" not in h["content"] for h in body["results"])


class SpyRerank:
    """Records the passages the ranker actually scores (audit B1)."""

    def __init__(self):
        self.docs: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        self.docs = list(documents)
        return None


def test_rerank_sees_identity_header_not_bare_content(monkeypatch, tmp_path):
    """Dense + BM25 already index title ▸ section; the reranker must score the
    SAME text or the header is discarded by the lane that decides final order
    (RAG-GAP-AUDIT B1). Cited content stays the bare body."""
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    rr = SpyRerank()
    client = TestClient(build_app(embed=SpyEmbed(), rerank=rr, data_dir=str(tmp_path / "gb")))
    body_text = "The company had 610 employees."
    client.post("/index", json={
        "tenant_id": "tenant-a", "product": "corporate", "document_id": "rep42",
        "title": "Northwind Q3 FY2024",
        "chunks": [{
            "index": 0, "content": body_text,
            "char_start": 0, "char_end": len(body_text), "page_start": 1, "page_end": 1,
            "section_path": "Overview",
        }],
    })
    hits = client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "employees",
    }).json()["results"]
    assert rr.docs, "rerank must be invoked"
    assert rr.docs[0] == "Northwind Q3 FY2024 ▸ Overview\n" + body_text
    assert hits and hits[0]["content"] == body_text


def test_rerank_bare_content_when_identity_header_disabled(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", False)
    rr = SpyRerank()
    client = TestClient(build_app(embed=SpyEmbed(), rerank=rr, data_dir=str(tmp_path / "gb")))
    body_text = "The company had 610 employees."
    client.post("/index", json={
        "tenant_id": "tenant-a", "product": "corporate", "document_id": "rep42",
        "title": "Northwind Q3 FY2024",
        "chunks": [{
            "index": 0, "content": body_text,
            "char_start": 0, "char_end": len(body_text), "page_start": 1, "page_end": 1,
            "section_path": "Overview",
        }],
    })
    client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "employees",
    })
    assert rr.docs == [body_text]
