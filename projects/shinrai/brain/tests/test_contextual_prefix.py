"""Stage 3.4 — optional LLM contextual prefix on retrieval_text.

The prefix is a retrieval signal only: it is prepended into the persisted
``retrieval_text`` (dense / BM25 / rerank) and must NEVER appear in stored,
returned, or cited ``content``. Absent / malformed prefix → today's compose.
"""
from __future__ import annotations

import hashlib

import numpy as np
from fastapi.testclient import TestClient

import shinrai_gbrain.server as server
from shinrai_gbrain.nsstore import ChunkRow
from shinrai_gbrain.server import _compose_retrieval_text, build_app


NS = {"tenant_id": "tenant-a", "product": "corporate"}
BODY = "Cash from operations was 340.1 million USD."
PREFIX = "zxqvprefix excerpt from VanArsdel Ltd FY2023 Q2 cash flow."


def _row(*, prefix: str | None = PREFIX) -> ChunkRow:
    return ChunkRow(
        chunk_id="c",
        document_id="d",
        title="",
        chunk_index=0,
        evidence_type="chunk",
        table_index=None,
        content=BODY,
        char_start=0,
        char_end=len(BODY),
        page_start=7,
        page_end=7,
        bbox=None,
        section_path="Cash Flow Statement",
        retrieval_prefix=prefix,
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


class NullRerank:
    @property
    def configured(self) -> bool:
        return True

    def rerank(self, query, documents, top_n):
        self.last_docs = list(documents)
        return None


def test_compose_puts_prefix_between_header_and_body_not_in_content(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row()
    txt = _compose_retrieval_text("file.txt", row, {"issuer": "VanArsdel Ltd."})
    assert PREFIX in txt
    assert txt.endswith(BODY)
    assert row.content == BODY
    assert PREFIX not in row.content
    # identity header still leads so BM25 company match is unchanged
    assert txt.startswith("VanArsdel Ltd.")


def test_compose_without_prefix_matches_today(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row(prefix=None)
    txt = _compose_retrieval_text("file.txt", row, {"issuer": "VanArsdel Ltd."})
    assert txt == "VanArsdel Ltd. ▸ Cash Flow Statement\n" + BODY


def test_whitespace_prefix_is_ignored(monkeypatch):
    monkeypatch.setattr(server, "IDENTITY_HEADER_ENABLED", True)
    row = _row(prefix="   \n\t  ")
    txt = _compose_retrieval_text("file.txt", row, {"issuer": "VanArsdel Ltd."})
    assert txt == "VanArsdel Ltd. ▸ Cash Flow Statement\n" + BODY


def test_index_embeds_prefix_search_returns_bare_content(tmp_path):
    spy = SpyEmbed()
    rr = NullRerank()
    client = TestClient(build_app(embed=spy, rerank=rr, data_dir=str(tmp_path / "gb")))
    r = client.post(
        "/index",
        json={
            **NS,
            "document_id": "d",
            "title": "file.txt",
            "chunks": [{"index": 0, "content": BODY, "retrieval_prefix": PREFIX}],
        },
    )
    assert r.status_code == 200
    assert any(PREFIX in t and BODY in t for t in spy.seen)
    hits = client.post("/search", json={**NS, "query": "zxqvprefix"}).json()["results"]
    assert hits
    assert hits[0]["content"] == BODY
    assert PREFIX not in hits[0]["content"]
    assert "retrieval_text" not in hits[0]
    assert PREFIX in rr.last_docs[0]
    assert BODY in rr.last_docs[0]


def test_malformed_prefix_does_not_422(tmp_path):
    client = TestClient(
        build_app(embed=SpyEmbed(), rerank=NullRerank(), data_dir=str(tmp_path / "gb"))
    )
    r = client.post(
        "/index",
        json={
            **NS,
            "document_id": "d",
            "title": "file.txt",
            "chunks": [{"index": 0, "content": BODY, "retrieval_prefix": 12}],
        },
    )
    assert r.status_code == 200
