"""Table-row meta rides retrieval_text (Stage 5.2) without polluting cited content."""
from __future__ import annotations

import hashlib

import numpy as np
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.nsstore import ChunkRow
from shinrai_gbrain.server import _index_text, build_app


def _row(**kw) -> ChunkRow:
    content = kw.get("content", "Cash from Operations     340.1")
    return ChunkRow(
        chunk_id="c", document_id="d", title="", chunk_index=0,
        evidence_type="chunk", table_index=None, content=content,
        char_start=0, char_end=len(content), page_start=7, page_end=7,
        bbox=None, section_id="s1", section_path="Cash Flow Statement",
        meta=kw.get("meta"),
    )


class SpyEmbed:
    def __init__(self):
        self.seen: list[str] = []

    @property
    def configured(self) -> bool:
        return True

    def embed(self, texts):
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


def test_row_label_enters_retrieval_text_not_content(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    meta = {
        "block_type": "table_row",
        "row_label": "Activity: Cash from Operations, USD mm: 340.1",
        "numbers": ["340.1"],
    }
    txt = _index_text("text_report_064.txt", _row(meta=meta), {
        "issuer": "VanArsdel Ltd.",
        "title_text": "Investor Relations Pack",
        "period": {"fy": 2023, "quarter": "Q2"},
        "lang": "en",
    })
    assert "USD mm: 340.1" in txt
    assert "VanArsdel Ltd." in txt
    assert _row(meta=meta).content == "Cash from Operations     340.1"


def test_index_persists_meta_and_bm25_matches_header_word(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    spy = SpyEmbed()
    client = TestClient(build_app(embed=spy, rerank=SpyRerank(), data_dir=str(tmp_path / "gb")))
    body = "Cash from Operations     340.1"
    r = client.post("/index", json={
        "tenant_id": "tenant-a", "product": "corporate",
        "document_id": "rep64", "title": "pack.txt",
        "identity": {"issuer": "VanArsdel Ltd.", "lang": "en", "source": "deterministic"},
        "chunks": [{
            "index": 0, "content": body, "primary_content": body,
            "section_path": "Cash Flow Statement",
            "meta": {
                "block_type": "table_row",
                "row_label": "Activity: Cash from Operations, USD mm: 340.1",
                "numbers": ["340.1"],
            },
        }],
    })
    assert r.status_code == 200
    assert any("USD mm" in t for t in spy.seen)
    hits = client.post("/search", json={
        "tenant_id": "tenant-a", "product": "corporate", "query": "USD mm",
    }).json()["results"]
    assert hits
    assert hits[0]["content"] == body
    assert "USD mm" not in hits[0]["content"]
    assert hits[0]["meta"]["row_label"].startswith("Activity:")
