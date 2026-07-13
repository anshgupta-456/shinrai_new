"""Section-aware retrieval (document-first RAG, Stage 5).

Everything here is layered ON TOP of the existing dense+BM25→RRF→rerank flow
(never replacing it): section-scoped + document-scoped retrieval, parent
expansion, a configurable score threshold, honest abstention, and duplicate
suppression. All knobs are opt-in and additive — a plain query behaves exactly
as before (plus an `abstained` flag).
"""
from __future__ import annotations

from tests.conftest import index_doc

NS = {"tenant_id": "tenant-a", "product": "corporate"}

# root ⊃ {第1章 [0,50), 第2章 [50,100)} — nested spans so a parent scope covers
# its subsections. Chunks are tagged to the DEEPEST section (s1/s2).
DOC = {
    **NS,
    "document_id": "d",
    "title": "規程",
    "chunks": [
        {"index": 0, "content": "alpha: 第1章の本文です。", "char_start": 0, "char_end": 20,
         "section_id": "s1", "section_path": "規程 › 第1章"},
        {"index": 1, "content": "beta: 第2章の本文です。", "char_start": 50, "char_end": 70,
         "section_id": "s2", "section_path": "規程 › 第2章"},
    ],
    "sections": [
        {"section_id": "root", "parent_id": None, "level": 1, "heading": "規程",
         "section_path": "規程", "char_start": 0, "char_end": 100, "page_start": 1, "page_end": 1},
        {"section_id": "s1", "parent_id": "root", "level": 2, "heading": "第1章",
         "section_path": "規程 › 第1章", "char_start": 0, "char_end": 50},
        {"section_id": "s2", "parent_id": "root", "level": 2, "heading": "第2章",
         "section_path": "規程 › 第2章", "char_start": 50, "char_end": 100},
    ],
}


def _search(client, query, **kw):
    return client.post("/search", json={**NS, "query": query, **kw}).json()


# ── section-scoped retrieval (subtree via nested char span) ──────────────────
def test_section_scoped_retrieval(client):
    client.post("/index", json=DOC)
    s1 = _search(client, "本文", document_id="d", section_id="s1")
    assert {c["chunk_index"] for c in s1["results"]} == {0}
    s2 = _search(client, "本文", document_id="d", section_id="s2")
    assert {c["chunk_index"] for c in s2["results"]} == {1}
    # a PARENT scope includes its subsections (nested span)
    root = _search(client, "本文", document_id="d", section_id="root")
    assert {c["chunk_index"] for c in root["results"]} == {0, 1}


def test_section_scope_requires_document_id(client):
    client.post("/index", json=DOC)
    r = client.post("/search", json={**NS, "query": "本文", "section_id": "s1"})
    assert r.status_code == 422


def test_unknown_section_scope_abstains(client):
    client.post("/index", json=DOC)
    r = _search(client, "本文", document_id="d", section_id="does-not-exist")
    assert r["results"] == [] and r["abstained"] is True


# ── document-scoped retrieval still works alongside sections ─────────────────
def test_document_scope_still_isolates(client):
    client.post("/index", json=DOC)
    index_doc(client, doc_id="other", chunks=[{"index": 0, "content": "alpha: 別文書の本文。"}])
    r = _search(client, "本文", document_id="d")
    assert r["results"] and all(c["document_id"] == "d" for c in r["results"])


# ── parent-section expansion ────────────────────────────────────────────────
def test_parent_expansion_returns_section_text(client):
    client.post("/index", json=DOC)
    r = _search(client, "第1章の本文", document_id="d", expand_parents=True)
    assert "sections" in r
    by_id = {s["section_id"]: s for s in r["sections"]}
    assert "s1" in by_id
    assert by_id["s1"]["section_path"] == "規程 › 第1章"
    assert "第1章の本文" in by_id["s1"]["content"]
    assert by_id["s1"]["truncated"] is False


def test_no_expansion_key_unless_requested(client):
    client.post("/index", json=DOC)
    r = _search(client, "本文", document_id="d")
    assert "sections" not in r
    assert "abstained" in r  # abstained is always present (additive)


# ── configurable threshold + honest abstention ──────────────────────────────
def test_min_score_threshold_and_abstention(client):
    client.post("/index", json=DOC)
    high = _search(client, "本文", document_id="d", min_score=1e9)
    assert high["results"] == [] and high["abstained"] is True
    low = _search(client, "本文", document_id="d", min_score=-1e9)
    assert low["results"] and low["abstained"] is False


def test_min_score_must_be_number(client):
    r = client.post("/search", json={**NS, "query": "本文", "min_score": "high"})
    assert r.status_code == 422


def test_abstains_on_empty_corpus(client):
    r = _search(client, "なにもない")
    assert r["results"] == [] and r["abstained"] is True


# ── duplicate suppression (default on, opt-out) ─────────────────────────────
def test_duplicate_suppression_default_on(client):
    dup = "gamma: まったく同じ内容の重複チャンクです。"
    client.post("/index", json={
        **NS, "document_id": "dup",
        "chunks": [
            {"index": 0, "content": dup},
            {"index": 1, "content": dup},  # byte-identical duplicate
            {"index": 2, "content": "delta: 異なる内容の段落。"},
        ],
    })
    r = _search(client, "重複チャンク", document_id="dup")
    assert len([c for c in r["results"] if c["content"] == dup]) == 1

    off = _search(client, "重複チャンク", document_id="dup", suppress_duplicates=False)
    assert len([c for c in off["results"] if c["content"] == dup]) == 2


# ── the additive abstained flag on a normal hit ─────────────────────────────
def test_abstained_flag_false_on_normal_hit(client):
    index_doc(client)
    r = _search(client, "議事録")
    assert r["results"] and r["abstained"] is False
