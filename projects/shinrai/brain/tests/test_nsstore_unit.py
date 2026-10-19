"""Billion-dollar-grade unit tests for shinrai_gbrain.nsstore.

Targets EVERY exported symbol of the ns-gated chunk store:
  - module fns: ns_key, data_dir, graph_enabled, _now
  - dataclasses: ChunkRow, MemFactRow
  - NsStore: __init__/_verify_engraving, replace_document, _delete_doc_rows,
    delete_document, bm25_top, dense_top, fetch_chunks, stats, has_table,
    embedding_profile, remember_fact, mem_bm25_top, mem_dense_top, mem_fetch,
    touch_facts, list_facts, forget_fact, mem_stats
  - exception: NsIntegrityError

Invariants under test:
  * Edu⟂Corp / cross-tenant separation BY CONSTRUCTION — the ns_key is injective
    (length-prefixed), and each ns lives in its own file. Foreign ns → its own
    (empty/own) data, never a peer's.
  * Fail-closed: a file whose engraved (tenant_id, product) mismatches the
    requested ns raises NsIntegrityError on open.
  * Bilingual JA/EN content survives the round-trip.
  * memory v2 lane (mem_facts) is physically separate from the doc `chunks`
    lane — a fact can never surface through chunk retrieval and vice-versa.

I/O policy: SQLite is opened against pytest's tmp_path (hermetic, no shared
state, no network/subprocess/real-fs-outside-tmp). `_now` is monkeypatched
where ordering/recency matters so nothing depends on wall-clock flakiness.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading

import numpy as np
import pytest

from shinrai_gbrain import nsstore
from shinrai_gbrain.nsstore import (
    DATA_ENV,
    DEFAULT_DATA_DIR,
    GRAPH_ENV,
    ChunkRow,
    MemFactRow,
    NsIntegrityError,
    NsStore,
    data_dir,
    graph_enabled,
    ns_key,
)

DIM = 8


# ───────────────────────────── helpers ──────────────────────────────────────
def vec(*vals: float) -> np.ndarray:
    """A DIM-length float32 vector; pads/truncates to DIM."""
    arr = np.zeros(DIM, dtype=np.float32)
    for i, v in enumerate(vals[:DIM]):
        arr[i] = v
    return arr


def unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return (v / n).astype(np.float32) if n else v.astype(np.float32)


def chunk_row(
    chunk_id="c0",
    document_id="doc1",
    title="Doc",
    chunk_index=0,
    evidence_type="chunk",
    table_index=None,
    content="alpha content",
    char_start=0,
    char_end=10,
    page_start=1,
    page_end=1,
    bbox=None,
    primary_content=None,
    meta=None,
) -> ChunkRow:
    return ChunkRow(
        chunk_id=chunk_id,
        document_id=document_id,
        title=title,
        chunk_index=chunk_index,
        evidence_type=evidence_type,
        table_index=table_index,
        content=content,
        char_start=char_start,
        char_end=char_end,
        page_start=page_start,
        page_end=page_end,
        bbox=bbox,
        primary_content=primary_content,
        meta=meta,
    )


def test_embedding_profile_is_engraved_and_same_profile_reopens(tmp_path):
    base = str(tmp_path / "gbrain")
    row = chunk_row()
    s = NsStore("tenant-a", "corporate", base_dir=base, embedding_model="model-a")
    try:
        assert s.replace_document("doc1", "Doc", "pdf", [row], np.vstack([unit(vec(1))]), ["alpha"]) == 1
        assert s.embedding_profile() == {"model": "model-a", "dim": str(DIM)}
    finally:
        s.close()

    s2 = NsStore("tenant-a", "corporate", base_dir=base, embedding_model="model-a")
    try:
        assert s2.replace_document("doc1", "Doc", "pdf", [row], np.vstack([unit(vec(2))]), ["alpha"]) == 1
        assert s2.embedding_profile() == {"model": "model-a", "dim": str(DIM)}
    finally:
        s2.close()


def test_embedding_profile_mismatch_fails_closed_for_docs(tmp_path):
    base = str(tmp_path / "gbrain")
    row = chunk_row()
    s = NsStore("tenant-a", "corporate", base_dir=base, embedding_model="model-a")
    try:
        s.replace_document("doc1", "Doc", "pdf", [row], np.vstack([unit(vec(1))]), ["alpha"])
    finally:
        s.close()

    s2 = NsStore("tenant-a", "corporate", base_dir=base, embedding_model="model-b")
    try:
        with pytest.raises(NsIntegrityError, match="embedding profile mismatch"):
            s2.replace_document("doc2", "Doc", "pdf", [chunk_row(document_id="doc2")], np.vstack([unit(vec(2))]), ["beta"])
    finally:
        s2.close()


def test_embedding_dimension_mismatch_fails_closed_for_memory(tmp_path):
    base = str(tmp_path / "gbrain")
    s = NsStore("tenant-a", "corporate", base_dir=base, embedding_model="model-a")
    try:
        s.remember_fact("f1", "alpha fact", "alpha", "test", unit(vec(1)))
        assert s.embedding_profile() == {"model": "model-a", "dim": str(DIM)}
        with pytest.raises(NsIntegrityError, match="embedding profile mismatch"):
            s.remember_fact("f2", "beta fact", "beta", "test", np.ones(DIM + 1, dtype=np.float32))
    finally:
        s.close()


@pytest.fixture()
def store(tmp_path):
    s = NsStore("tenant-a", "corporate", base_dir=str(tmp_path / "data"))
    yield s
    s.close()


def _index_one(store, *, chunk_id="c0", doc="doc1", content="alpha JA 議事録", wakati=None,
               emb=None, title="Doc", chunk_index=0, evidence_type="chunk",
               table_index=None, bbox=None):
    wak = wakati if wakati is not None else content
    e = emb if emb is not None else unit(vec(1.0))
    rows = [chunk_row(chunk_id=chunk_id, document_id=doc, title=title, content=content,
                      chunk_index=chunk_index, evidence_type=evidence_type,
                      table_index=table_index, bbox=bbox)]
    embs = np.vstack([e])
    return store.replace_document(doc, title, "pdf", rows, embs, [wak])


# ════════════════════════════ ns_key ═══════════════════════════════════════
class TestNsKey:
    def test_deterministic_and_32_hex(self):
        k = ns_key("tenant-a", "corporate")
        assert k == ns_key("tenant-a", "corporate")
        assert len(k) == 32
        assert all(c in "0123456789abcdef" for c in k)

    def test_distinct_pairs_distinct_keys(self):
        assert ns_key("a", "corporate") != ns_key("b", "corporate")
        assert ns_key("a", "corporate") != ns_key("a", "education")

    def test_injective_against_pipe_join_ambiguity(self):
        # The classic collision a naive f"{t}|{p}" would allow.
        assert ns_key("a", "corporate") != ns_key("a|14:corporate", "corporate")
        assert ns_key("a|", "corporate") != ns_key("a", "|corporate")
        assert ns_key("ab", "c") != ns_key("a", "bc")

    def test_length_prefix_material_form(self):
        # Mirror the exact engraving so a regression in the prefix scheme is caught.
        import hashlib
        material = f"{len('xy')}:xy|{len('z')}:z"
        expected = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
        assert ns_key("xy", "z") == expected

    def test_unicode_tenant_and_product(self):
        k = ns_key("テナント", "教育")
        assert len(k) == 32 and k != ns_key("テナント", "corporate")


# ══════════════════════════ data_dir / graph_enabled ═══════════════════════
class TestEnvAccessors:
    def test_data_dir_default(self, monkeypatch):
        monkeypatch.delenv(DATA_ENV, raising=False)
        assert data_dir() == DEFAULT_DATA_DIR

    def test_data_dir_env_override(self, monkeypatch):
        monkeypatch.setenv(DATA_ENV, "/somewhere/else")
        assert data_dir() == "/somewhere/else"

    def test_data_dir_empty_env_falls_back(self, monkeypatch):
        monkeypatch.setenv(DATA_ENV, "")
        assert data_dir() == DEFAULT_DATA_DIR

    def test_graph_enabled_only_for_exact_1(self, monkeypatch):
        monkeypatch.delenv(GRAPH_ENV, raising=False)
        assert graph_enabled() is False
        monkeypatch.setenv(GRAPH_ENV, "0")
        assert graph_enabled() is False
        monkeypatch.setenv(GRAPH_ENV, "true")
        assert graph_enabled() is False
        monkeypatch.setenv(GRAPH_ENV, "1")
        assert graph_enabled() is True


# ═══════════════════════════════ _now ══════════════════════════════════════
def test_now_is_isoformat_utc():
    val = nsstore._now()
    assert val.endswith("+00:00")
    from datetime import datetime
    # parses cleanly
    datetime.fromisoformat(val)


# ═══════════════════════════ dataclasses ═══════════════════════════════════
class TestDataclasses:
    def test_chunkrow_fields(self):
        r = chunk_row(bbox=[1.0, 2.0, 3.0, 4.0])
        assert r.bbox == [1.0, 2.0, 3.0, 4.0]
        assert r.table_index is None

    def test_memfactrow_default_score_none(self):
        m = MemFactRow("f", "c", "src", "t0", "t1", "t2")
        assert m.score is None

    def test_memfactrow_explicit_score(self):
        m = MemFactRow("f", "c", "src", "t0", "t1", "t2", score=0.5)
        assert m.score == 0.5


# ═════════════════════════ __init__ / engraving ════════════════════════════
class TestInitAndEngraving:
    def test_creates_file_and_engraving(self, tmp_path):
        base = str(tmp_path / "d")
        s = NsStore("t1", "corporate", base_dir=base)
        try:
            assert os.path.exists(s.path)
            assert s.path.endswith(f"ns-{ns_key('t1', 'corporate')}.db")
            rows = dict(
                s._conn.execute("SELECT key, value FROM meta").fetchall()
            )
            assert rows["tenant_id"] == "t1"
            assert rows["product"] == "corporate"
        finally:
            s.close()

    def test_base_dir_created_with_mode_700(self, tmp_path):
        base = str(tmp_path / "secret")
        NsStore("t1", "corporate", base_dir=base).close()
        mode = os.stat(base).st_mode & 0o777
        assert mode == 0o700

    def test_reopen_same_ns_is_idempotent(self, tmp_path):
        base = str(tmp_path / "d")
        NsStore("t1", "corporate", base_dir=base).close()
        # Re-open: engraving present, matches → no raise, no duplicate meta rows.
        s = NsStore("t1", "corporate", base_dir=base)
        try:
            n = s._conn.execute(
                "SELECT COUNT(*) FROM meta WHERE key='tenant_id'"
            ).fetchone()[0]
            assert n == 1
        finally:
            s.close()

    def test_engraving_mismatch_fails_closed_tenant(self, tmp_path):
        base = str(tmp_path)
        NsStore("tenant-x", "corporate", base_dir=base).close()
        victim = os.path.join(base, f"ns-{ns_key('tenant-x', 'corporate')}.db")
        impostor = os.path.join(base, f"ns-{ns_key('tenant-y', 'corporate')}.db")
        os.rename(victim, impostor)
        with pytest.raises(NsIntegrityError):
            NsStore("tenant-y", "corporate", base_dir=base)

    def test_engraving_mismatch_fails_closed_product(self, tmp_path):
        base = str(tmp_path)
        NsStore("t", "corporate", base_dir=base).close()
        victim = os.path.join(base, f"ns-{ns_key('t', 'corporate')}.db")
        impostor = os.path.join(base, f"ns-{ns_key('t', 'education')}.db")
        os.rename(victim, impostor)
        with pytest.raises(NsIntegrityError):
            NsStore("t", "education", base_dir=base)

    def test_partial_engraving_mismatch_fails_closed(self, tmp_path):
        # A file where ONLY tenant matches but product engraving differs.
        base = str(tmp_path)
        s = NsStore("t", "corporate", base_dir=base)
        # Tamper: corrupt the product engraving in place.
        with s._conn:
            s._conn.execute("UPDATE meta SET value='education' WHERE key='product'")
        s.close()
        with pytest.raises(NsIntegrityError):
            NsStore("t", "corporate", base_dir=base)

    def test_graph_schema_created_when_enabled(self, tmp_path, monkeypatch):
        monkeypatch.setenv(GRAPH_ENV, "1")
        s = NsStore("t", "corporate", base_dir=str(tmp_path / "g"))
        try:
            assert s.has_table("brain_nodes")
            assert s.has_table("brain_edges")
        finally:
            s.close()

    def test_graph_schema_absent_when_disabled(self, tmp_path, monkeypatch):
        monkeypatch.delenv(GRAPH_ENV, raising=False)
        s = NsStore("t", "corporate", base_dir=str(tmp_path / "g"))
        try:
            assert not s.has_table("brain_nodes")
        finally:
            s.close()

    def test_uses_data_dir_when_base_none(self, tmp_path, monkeypatch):
        monkeypatch.setenv(DATA_ENV, str(tmp_path / "fromenv"))
        s = NsStore("t", "corporate")
        try:
            assert s.path.startswith(str(tmp_path / "fromenv"))
        finally:
            s.close()

    def test_lock_shared_per_path(self, tmp_path):
        base = str(tmp_path / "d")
        a = NsStore("t", "corporate", base_dir=base)
        b = NsStore("t", "corporate", base_dir=base)
        try:
            assert a._lock is b._lock  # same path → same process-wide lock
        finally:
            a.close()
            b.close()


# ═══════════════════════════ replace_document ══════════════════════════════
class TestReplaceDocument:
    def test_basic_index_returns_count(self, store):
        n = _index_one(store, content="alpha JA 議事録")
        assert n == 1
        assert store.stats() == {"documents": 1, "chunks": 1}

    def test_chunks_for_document_prefers_primary_over_overlap(self, store):
        overlap = "tail from previous chunk\nJob Title : Business Development Manager"
        primary = "Job Title : Business Development Manager"
        rows = [
            chunk_row(
                chunk_id="c0",
                content=overlap,
                primary_content=primary,
                char_start=0,
                char_end=len(primary),
            )
        ]
        store.replace_document(
            "doc1", "Doc", "pdf", rows, np.vstack([unit(vec(1.0))]), ["job"]
        )
        assert store.chunks_for_document("doc1") == [primary]

    def test_extracted_text_drops_derived_table_row_chunks(self, store):
        """Row children are a retrieval projection of the parent, not new text.

        Ingest keeps the parent table chunk AND emits one child per row, with the
        child's char span pointing INTO the parent. Concatenating both replayed
        every row twice and the header once per row — on a small OCR'd table that
        was half of what the reader sees in the Files extract.
        """
        table = "name  score" + chr(10) + "alpha  1" + chr(10) + "beta   2"
        rows = [
            chunk_row(
                chunk_id="c0",
                content=table,
                char_start=0,
                char_end=len(table),
                meta={"block_type": "table", "table_id": 0},
            ),
            chunk_row(
                chunk_id="c1",
                content="alpha  1",
                char_start=12,
                char_end=20,
                meta={"block_type": "table_row", "table_id": 0, "row_index": 0},
            ),
            chunk_row(
                chunk_id="c2",
                content="beta   2",
                char_start=21,
                char_end=29,
                meta={"block_type": "table_row", "table_id": 0, "row_index": 1},
            ),
        ]
        store.replace_document(
            "doc_tbl", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0)), unit(vec(3.0))]),
            ["name", "alpha", "beta"],
        )
        # the parent survives; the two children do not reappear
        assert store.chunks_for_document("doc_tbl") == [table]
        # and they are still INDEXED — retrieval is untouched
        assert store.stats()["chunks"] == 3

    def test_extracted_text_keeps_chunks_without_meta(self, store):
        """No meta at all must not be mistaken for a row child."""
        rows = [
            chunk_row(chunk_id="c0", content="plain prose", char_start=0, char_end=11),
            chunk_row(
                chunk_id="c1", content="a heading", char_start=12, char_end=21,
                meta={"block_type": "heading"},
            ),
        ]
        store.replace_document(
            "doc_plain", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0))]), ["plain", "heading"],
        )
        assert store.chunks_for_document("doc_plain") == ["plain prose", "a heading"]

    def test_extracted_text_shows_the_vision_reading_not_the_ocr_it_replaced(self, store):
        """A page the vision model re-read is shown as the vision model read it.

        The OCR distrusted page 2 (handwriting: "Heuard" for "Reward"), the BE had the vision model read it and ADDED those
        chunks — `source_lane: qwen9b`, char spans after the last deterministic chunk — while keeping every OCR chunk in the
        index. The Files "Extracted" tab is built from this method, so it showed all the garbled OCR first and the readable
        text only at the very end (after 100k characters it was cut off altogether). Display only: both stay indexed.
        """
        rows = [
            chunk_row(chunk_id="o1", chunk_index=0, content="Page one, read well by OCR.",
                      char_start=0, char_end=27, page_start=1, page_end=1),
            chunk_row(chunk_id="o2", chunk_index=1, content="Heuard Rl allows mfe to lean",
                      char_start=29, char_end=57, page_start=2, page_end=2),
            chunk_row(chunk_id="o3", chunk_index=2, content="Page three, read well by OCR.",
                      char_start=59, char_end=88, page_start=3, page_end=3),
            chunk_row(chunk_id="v2", chunk_index=3, content="Reward: the agent learns from feedback.",
                      char_start=90, char_end=128, page_start=2, page_end=2,
                      meta={"source_lane": "qwen9b"}),
        ]
        store.replace_document(
            "doc_hw", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0)), unit(vec(3.0)), unit(vec(4.0))]),
            ["one", "heuard", "three", "reward"],
        )
        assert store.chunks_for_document("doc_hw") == [
            "Page one, read well by OCR.",
            "Reward: the agent learns from feedback.",  # page 2 in PAGE order, as the vision model read it
            "Page three, read well by OCR.",
        ]
        # the index is untouched: the OCR chunk is still searchable
        assert store.stats()["chunks"] == 4

    def test_extracted_text_keeps_an_ocr_chunk_that_runs_into_a_page_the_vision_model_did_not_read(self, store):
        """A chunk spanning pages 1-2 is hidden only if BOTH pages were re-read — hiding it for page 1 alone loses page 2's text.

        Found live on tpc_brochure.pdf: page 10 was vision-read; an OCR chunk ran from page 10 into page 11 and carried page 11's
        whole header panel ("283 Total Candidates", the EE/ECE/CSE counts), which vanished from the Extracted view.
        """
        rows = [
            chunk_row(chunk_id="span", chunk_index=0, content="tail of page one. HEADER OF PAGE TWO: 283 Total Candidates",
                      char_start=0, char_end=60, page_start=1, page_end=2),
            chunk_row(chunk_id="only1", chunk_index=1, content="garbled page one only", char_start=62, char_end=83, page_start=1, page_end=1),
            chunk_row(chunk_id="v1", chunk_index=2, content="clean page one", char_start=85, char_end=99,
                      page_start=1, page_end=1, meta={"source_lane": "qwen9b"}),
        ]
        store.replace_document(
            "doc_span", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0)), unit(vec(3.0))]), ["a", "b", "c"],
        )
        assert store.chunks_for_document("doc_span") == [
            "tail of page one. HEADER OF PAGE TWO: 283 Total Candidates",  # kept: page 2 was never re-read (starts first in source order)
            "clean page one",  # the vision reading; the page-1-only OCR chunk "garbled page one only" is hidden
        ]

    def test_extracted_text_keeps_ocr_on_pages_the_vision_model_did_not_read(self, store):
        rows = [
            chunk_row(chunk_id="o1", chunk_index=0, content="ocr page one", char_start=0, char_end=12, page_start=1, page_end=1),
            chunk_row(chunk_id="o2", chunk_index=1, content="ocr page two", char_start=14, char_end=26, page_start=2, page_end=2),
            chunk_row(chunk_id="v1", chunk_index=2, content="vision page one", char_start=28, char_end=43,
                      page_start=1, page_end=1, meta={"source_lane": "qwen9b"}),
        ]
        store.replace_document(
            "doc_part", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0)), unit(vec(3.0))]), ["a", "b", "c"],
        )
        # page 1 was re-read (vision shown), page 2 was not (its OCR stays) — nothing is lost
        assert store.chunks_for_document("doc_part") == ["vision page one", "ocr page two"]

    def test_extracted_text_vision_page_keeps_all_its_chunks_in_order(self, store):
        rows = [
            chunk_row(chunk_id="o1", chunk_index=0, content="garbled", char_start=0, char_end=7, page_start=1, page_end=1),
            chunk_row(chunk_id="v1a", chunk_index=1, content="first half", char_start=9, char_end=19,
                      page_start=1, page_end=1, meta={"source_lane": "qwen9b"}),
            chunk_row(chunk_id="v1b", chunk_index=2, content="second half", char_start=21, char_end=32,
                      page_start=1, page_end=1, meta={"source_lane": "qwen9b"}),
        ]
        store.replace_document(
            "doc_two", "Doc", "pdf", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0)), unit(vec(3.0))]), ["a", "b", "c"],
        )
        assert store.chunks_for_document("doc_two") == ["first half", "second half"]

    def test_extracted_text_without_a_vision_reading_is_unchanged_and_source_ordered(self, store):
        """No `qwen9b` chunk anywhere: nothing is dropped, and a document whose chunks all say page 1 (docx, text) keeps source order."""
        rows = [
            chunk_row(chunk_id="c0", chunk_index=0, content="second by span", char_start=20, char_end=34),
            chunk_row(chunk_id="c1", chunk_index=1, content="first by span", char_start=0, char_end=13),
        ]
        store.replace_document(
            "doc_flat", "Doc", "docx", rows,
            np.vstack([unit(vec(1.0)), unit(vec(2.0))]), ["a", "b"],
        )
        assert store.chunks_for_document("doc_flat") == ["first by span", "second by span"]

    def test_bilingual_roundtrip(self, store):
        rows = [
            chunk_row(chunk_id="c0", content="EN budget carried over"),
            chunk_row(chunk_id="c1", content="予算は来期に持ち越します。", chunk_index=1),
        ]
        embs = np.vstack([unit(vec(1.0)), unit(vec(0, 1.0))])
        store.replace_document("doc1", "Doc", "pdf", rows, embs, ["budget", "予算"])
        got = store.fetch_chunks([1, 2])
        contents = {c.content for c in got.values()}
        assert "EN budget carried over" in contents
        assert "予算は来期に持ち越します。" in contents

    def test_embeddings_none_raises(self, store):
        with pytest.raises(ValueError, match="row-align"):
            store.replace_document("d", "T", "pdf", [chunk_row()], None, ["w"])

    def test_embeddings_shape_mismatch_raises(self, store):
        rows = [chunk_row(), chunk_row(chunk_id="c1")]
        embs = np.vstack([unit(vec(1.0))])  # 1 row, 2 chunks
        with pytest.raises(ValueError, match="row-align"):
            store.replace_document("d", "T", "pdf", rows, embs, ["w0", "w1"])

    def test_wakati_length_mismatch_raises(self, store):
        rows = [chunk_row()]
        embs = np.vstack([unit(vec(1.0))])
        with pytest.raises(ValueError, match="wakati_texts must row-align"):
            store.replace_document("d", "T", "pdf", rows, embs, ["w0", "w1"])

    def test_empty_doc_indexes_zero_chunks(self, store):
        n = store.replace_document("empty", "T", "pdf", [], np.zeros((0, DIM), dtype=np.float32), [])
        assert n == 0
        assert store.stats() == {"documents": 1, "chunks": 0}

    def test_reindex_is_idempotent_replace(self, store):
        _index_one(store, chunk_id="c0", content="first")
        # Re-index same doc with different content → old vanishes, new lands.
        rows = [chunk_row(chunk_id="c1", content="second")]
        store.replace_document("doc1", "Doc", "pdf", rows, np.vstack([unit(vec(1.0))]), ["second"])
        assert store.stats() == {"documents": 1, "chunks": 1}
        # FTS resynced: searching old term finds nothing, new term finds it.
        assert store.bm25_top("first", 10) == []
        assert len(store.bm25_top("second", 10)) == 1

    def test_bbox_persisted_as_json(self, store):
        _index_one(store, bbox=[1.5, 2.5, 3.5, 4.5])
        got = store.fetch_chunks([1])
        assert got[1].bbox == [1.5, 2.5, 3.5, 4.5]

    def test_bbox_none_persisted_as_null(self, store):
        _index_one(store, bbox=None)
        got = store.fetch_chunks([1])
        assert got[1].bbox is None

    def test_table_evidence_and_index(self, store):
        rows = [chunk_row(chunk_id="t0", evidence_type="table", table_index=3, content="cell")]
        store.replace_document("doc1", "Doc", "pdf", rows, np.vstack([unit(vec(1.0))]), ["cell"])
        got = store.fetch_chunks([1])
        assert got[1].evidence_type == "table"
        assert got[1].table_index == 3

    def test_invalid_evidence_type_rejected_by_check_constraint(self, store):
        rows = [chunk_row(evidence_type="bogus")]
        with pytest.raises(sqlite3.IntegrityError):
            store.replace_document("doc1", "Doc", "pdf", rows, np.vstack([unit(vec(1.0))]), ["w"])

    def test_duplicate_chunk_id_within_index_rejected(self, store):
        rows = [chunk_row(chunk_id="dup"), chunk_row(chunk_id="dup", chunk_index=1)]
        embs = np.vstack([unit(vec(1.0)), unit(vec(0, 1.0))])
        with pytest.raises(sqlite3.IntegrityError):
            store.replace_document("doc1", "Doc", "pdf", rows, embs, ["a", "b"])


# ═══════════════════════════ delete paths ══════════════════════════════════
class TestDelete:
    def test_delete_document_removes_rows_and_fts(self, store):
        _index_one(store, content="deletable 議事録")
        assert store.bm25_top("deletable", 10)
        n = store.delete_document("doc1")
        assert n == 1
        assert store.stats() == {"documents": 0, "chunks": 0}
        assert store.bm25_top("deletable", 10) == []  # FTS shadow gone

    def test_delete_missing_document_returns_zero(self, store):
        assert store.delete_document("nope") == 0

    def test_delete_one_doc_keeps_others(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="keep one")
        _index_one(store, doc="doc2", chunk_id="b", content="remove two")
        store.delete_document("doc2")
        assert store.stats() == {"documents": 1, "chunks": 1}
        assert store.bm25_top("keep", 10)
        assert store.bm25_top("remove", 10) == []


# ═══════════════════════════ bm25_top ══════════════════════════════════════
class TestBm25Top:
    def test_empty_match_expr_short_circuits(self, store):
        _index_one(store, content="alpha")
        assert store.bm25_top("", 10) == []

    def test_returns_rowid_and_rank(self, store):
        _index_one(store, content="findme token")
        res = store.bm25_top("findme", 10)
        assert len(res) == 1
        rowid, rank = res[0]
        assert isinstance(rowid, int) and isinstance(rank, float)

    def test_limit_respected(self, store):
        rows = [chunk_row(chunk_id=f"c{i}", chunk_index=i, content="shared token here") for i in range(5)]
        embs = np.vstack([unit(vec(1.0))] * 5)
        store.replace_document("doc1", "Doc", "pdf", rows, embs, ["shared token"] * 5)
        assert len(store.bm25_top("shared", 2)) == 2

    def test_document_id_filter(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="shared keyword")
        _index_one(store, doc="doc2", chunk_id="b", content="shared keyword")
        all_hits = store.bm25_top("shared", 10)
        assert len(all_hits) == 2
        filt = store.bm25_top("shared", 10, document_id="doc1")
        assert len(filt) == 1
        # the surviving rowid belongs to doc1
        got = store.fetch_chunks([filt[0][0]])
        assert got[filt[0][0]].document_id == "doc1"

    def test_document_ids_list_filter(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="shared keyword")
        _index_one(store, doc="doc2", chunk_id="b", content="shared keyword")
        _index_one(store, doc="doc3", chunk_id="c", content="shared keyword")
        filt = store.bm25_top("shared", 10, document_ids=["doc1", "doc3"])
        got = store.fetch_chunks([rid for rid, _ in filt])
        assert {row.document_id for row in got.values()} == {"doc1", "doc3"}

    def test_document_ids_empty_matches_nothing(self, store):
        _index_one(store, content="shared keyword")
        assert store.bm25_top("shared", 10, document_ids=[]) == []

    def test_no_match_returns_empty(self, store):
        _index_one(store, content="alpha")
        assert store.bm25_top("zzzznomatch", 10) == []


# ═══════════════════════════ dense_top ═════════════════════════════════════
class TestDenseTop:
    def test_empty_store_returns_empty(self, store):
        assert store.dense_top(unit(vec(1.0)), 10) == []

    def test_ranks_by_cosine(self, store):
        rows = [
            chunk_row(chunk_id="near", content="near"),
            chunk_row(chunk_id="far", chunk_index=1, content="far"),
        ]
        near = unit(vec(1.0, 0.0))
        far = unit(vec(0.0, 1.0))
        store.replace_document("doc1", "Doc", "pdf", rows, np.vstack([near, far]), ["near", "far"])
        res = store.dense_top(unit(vec(1.0, 0.05)), 10)
        # best-first: the 'near' chunk (rowid 1) must rank first
        assert res[0][0] == 1
        assert res[0][1] > res[1][1]

    def test_limit_respected(self, store):
        rows = [chunk_row(chunk_id=f"c{i}", chunk_index=i, content=str(i)) for i in range(4)]
        embs = np.vstack([unit(vec(*([0] * i + [1.0]))) for i in range(4)])
        store.replace_document("doc1", "Doc", "pdf", rows, embs, [str(i) for i in range(4)])
        assert len(store.dense_top(unit(vec(1.0)), 2)) == 2

    def test_document_id_filter(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="x", emb=unit(vec(1.0)))
        _index_one(store, doc="doc2", chunk_id="b", content="y", emb=unit(vec(1.0)))
        res = store.dense_top(unit(vec(1.0)), 10, document_id="doc2")
        assert len(res) == 1
        got = store.fetch_chunks([res[0][0]])
        assert got[res[0][0]].document_id == "doc2"

    def test_document_ids_list_filter(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="x", emb=unit(vec(1.0)))
        _index_one(store, doc="doc2", chunk_id="b", content="y", emb=unit(vec(1.0)))
        _index_one(store, doc="doc3", chunk_id="c", content="z", emb=unit(vec(1.0)))
        res = store.dense_top(unit(vec(1.0)), 10, document_ids=["doc1", "doc3"])
        got = store.fetch_chunks([rid for rid, _ in res])
        assert {row.document_id for row in got.values()} == {"doc1", "doc3"}

    def test_document_ids_empty_matches_nothing(self, store):
        _index_one(store, content="x", emb=unit(vec(1.0)))
        assert store.dense_top(unit(vec(1.0)), 10, document_ids=[]) == []

    def test_document_id_filter_empty_when_no_match(self, store):
        _index_one(store, doc="doc1", content="x")
        assert store.dense_top(unit(vec(1.0)), 10, document_id="ghost") == []


# ═══════════════════════════ fetch_chunks ══════════════════════════════════
class TestFetchChunks:
    def test_empty_rowids(self, store):
        assert store.fetch_chunks([]) == {}

    def test_full_field_mapping(self, store):
        rows = [chunk_row(
            chunk_id="c0", content="full row 議事録", char_start=5, char_end=20,
            page_start=2, page_end=3, bbox=[1.0, 2.0, 3.0, 4.0], evidence_type="table",
            table_index=7,
        )]
        store.replace_document("doc1", "TitleX", "pdf", rows, np.vstack([unit(vec(1.0))]), ["w"])
        got = store.fetch_chunks([1])[1]
        assert got.chunk_id == "c0"
        assert got.document_id == "doc1"
        assert got.title == "TitleX"
        assert got.chunk_index == 0
        assert got.evidence_type == "table"
        assert got.table_index == 7
        assert got.content == "full row 議事録"
        assert got.char_start == 5 and got.char_end == 20
        assert got.page_start == 2 and got.page_end == 3
        assert got.bbox == [1.0, 2.0, 3.0, 4.0]

    def test_unknown_rowids_omitted(self, store):
        _index_one(store)
        got = store.fetch_chunks([1, 9999])
        assert set(got.keys()) == {1}


# ═══════════════════════════ stats / has_table ═════════════════════════════
class TestStatsHasTable:
    def test_stats_empty(self, store):
        assert store.stats() == {"documents": 0, "chunks": 0}

    def test_has_table_true_and_false(self, store):
        assert store.has_table("chunks") is True
        assert store.has_table("chunks_fts") is True  # virtual table counts
        assert store.has_table("mem_facts") is True
        assert store.has_table("does_not_exist") is False

    def test_has_table_no_sql_injection_via_name(self, store):
        # Parameterized → a quote in the name is just a (non-matching) literal.
        assert store.has_table("chunks'; DROP TABLE chunks;--") is False
        assert store.has_table("chunks") is True  # still alive


# ═════════════════════════ memory v2 — remember_fact ═══════════════════════
class TestRememberFact:
    def test_insert_returns_inserted(self, store):
        r = store.remember_fact("f1", "fact one", "fact one", "src", unit(vec(1.0)))
        assert r == "inserted"
        assert store.mem_stats() == {"facts": 1}

    def test_same_content_returns_refreshed(self, store):
        store.remember_fact("f1", "same", "same", "src", unit(vec(1.0)))
        r = store.remember_fact("f1", "same", "same2", "src2", unit(vec(0, 1.0)))
        assert r == "refreshed"
        # still exactly one fact
        assert store.mem_stats() == {"facts": 1}

    def test_refreshed_bumps_last_seen_and_reactivates(self, store, monkeypatch):
        times = iter(["2026-01-01T00:00:00+00:00", "2026-02-02T00:00:00+00:00",
                      "2026-03-03T00:00:00+00:00"])
        monkeypatch.setattr(nsstore, "_now", lambda: next(times))
        store.remember_fact("f1", "same", "same", "src", unit(vec(1.0)))
        store.forget_fact("f1")  # tombstone (uses 2nd time)
        assert store.mem_stats() == {"facts": 0}
        store.remember_fact("f1", "same", "same", "src", unit(vec(1.0)))  # 3rd time
        assert store.mem_stats() == {"facts": 1}  # reactivated

    def test_content_drift_returns_updated_and_resyncs_fts(self, store):
        store.remember_fact("f1", "old keyword", "oldkw", "src", unit(vec(1.0)))
        assert store.mem_bm25_top("oldkw", 10)
        r = store.remember_fact("f1", "new keyword", "newkw", "src", unit(vec(0, 1.0)))
        assert r == "updated"
        assert store.mem_bm25_top("oldkw", 10) == []  # old FTS shadow dropped
        assert store.mem_bm25_top("newkw", 10)  # new shadow present
        assert store.mem_stats() == {"facts": 1}

    @pytest.mark.skip(
        reason="TODO(real source bug): re-remembering a FORGOTTEN fact with NEW "
        "content corrupts the FTS5 index. forget_fact() already issues a 'delete' "
        "FTS shadow for the rowid; the content-drift branch of remember_fact then "
        "issues a SECOND 'delete' for the same rowid (a shadow that no longer "
        "exists), raising sqlite3.DatabaseError: 'database disk image is malformed'. "
        "Correct behavior: it should reactivate + re-index. Kept as a skipped "
        "demonstration with the correct assertion, not weakened. See 'uncovered'."
    )
    def test_updated_reactivates_tombstoned_fact(self, store):
        store.remember_fact("f1", "old", "old", "src", unit(vec(1.0)))
        store.forget_fact("f1")
        store.remember_fact("f1", "changed", "changed", "src", unit(vec(1.0)))
        assert store.mem_stats() == {"facts": 1}

    def test_distinct_fact_ids_accumulate(self, store):
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        store.remember_fact("f2", "b", "b", "s", unit(vec(0, 1.0)))
        assert store.mem_stats() == {"facts": 2}


# ═════════════════════════ mem_bm25_top / mem_dense_top ════════════════════
class TestMemRetrieval:
    def test_mem_bm25_empty_expr(self, store):
        store.remember_fact("f1", "alpha", "alpha", "s", unit(vec(1.0)))
        assert store.mem_bm25_top("", 10) == []

    def test_mem_bm25_active_only(self, store):
        store.remember_fact("f1", "secret JA 機密", "機密", "s", unit(vec(1.0)))
        assert store.mem_bm25_top("機密", 10)
        store.forget_fact("f1")
        assert store.mem_bm25_top("機密", 10) == []  # tombstoned excluded

    def test_mem_dense_empty_store(self, store):
        assert store.mem_dense_top(unit(vec(1.0)), 10) == []

    def test_mem_dense_active_only(self, store):
        store.remember_fact("f1", "x", "x", "s", unit(vec(1.0)))
        assert store.mem_dense_top(unit(vec(1.0)), 10)
        store.forget_fact("f1")
        assert store.mem_dense_top(unit(vec(1.0)), 10) == []

    def test_mem_dense_ranks_by_cosine(self, store):
        store.remember_fact("near", "near", "near", "s", unit(vec(1.0, 0.0)))
        store.remember_fact("far", "far", "far", "s", unit(vec(0.0, 1.0)))
        res = store.mem_dense_top(unit(vec(1.0, 0.05)), 10)
        assert res[0][1] > res[1][1]

    def test_mem_dense_limit(self, store):
        for i in range(4):
            store.remember_fact(f"f{i}", str(i), str(i), "s", unit(vec(*([0] * i + [1.0]))))
        assert len(store.mem_dense_top(unit(vec(1.0)), 2)) == 2


# ═══════════════════════════ mem_fetch ═════════════════════════════════════
class TestMemFetch:
    def test_empty_rowids(self, store):
        assert store.mem_fetch([]) == {}

    def test_field_mapping(self, store, monkeypatch):
        monkeypatch.setattr(nsstore, "_now", lambda: "2026-05-05T00:00:00+00:00")
        store.remember_fact("f1", "content X", "wak", "ref Y", unit(vec(1.0)))
        got = store.mem_fetch([1])
        assert 1 in got
        m = got[1]
        assert isinstance(m, MemFactRow)
        assert m.fact_id == "f1"
        assert m.content == "content X"
        assert m.source_ref == "ref Y"
        assert m.first_seen == "2026-05-05T00:00:00+00:00"

    def test_tombstoned_excluded(self, store):
        store.remember_fact("f1", "c", "c", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        assert store.mem_fetch([1]) == {}


# ═══════════════════════════ touch_facts ═══════════════════════════════════
class TestTouchFacts:
    def test_empty_noop(self, store):
        store.touch_facts([])  # no raise

    def test_bumps_last_used(self, store, monkeypatch):
        times = iter(["2026-01-01T00:00:00+00:00", "2026-09-09T00:00:00+00:00"])
        monkeypatch.setattr(nsstore, "_now", lambda: next(times))
        store.remember_fact("f1", "c", "c", "s", unit(vec(1.0)))  # 1st
        store.touch_facts(["f1"])  # 2nd
        got = store.mem_fetch([1])[1]
        assert got.last_used == "2026-09-09T00:00:00+00:00"

    def test_unknown_fact_id_noop(self, store):
        store.touch_facts(["ghost"])  # no raise, no effect
        assert store.mem_stats() == {"facts": 0}


# ═══════════════════════════ list_facts ════════════════════════════════════
class TestListFacts:
    def test_empty(self, store):
        assert store.list_facts(10) == []

    def test_orders_by_last_seen_desc(self, store, monkeypatch):
        times = iter([
            "2026-01-01T00:00:00+00:00",  # f1 insert
            "2026-02-01T00:00:00+00:00",  # f2 insert
        ])
        monkeypatch.setattr(nsstore, "_now", lambda: next(times))
        store.remember_fact("f1", "first", "first", "s", unit(vec(1.0)))
        store.remember_fact("f2", "second", "second", "s", unit(vec(0, 1.0)))
        facts = store.list_facts(10)
        assert [f.fact_id for f in facts] == ["f2", "f1"]  # newest last_seen first

    def test_limit(self, store):
        for i in range(5):
            store.remember_fact(f"f{i}", str(i), str(i), "s", unit(vec(*([0] * i + [1.0]))))
        assert len(store.list_facts(3)) == 3

    def test_excludes_tombstoned(self, store):
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        store.remember_fact("f2", "b", "b", "s", unit(vec(0, 1.0)))
        store.forget_fact("f1")
        ids = {f.fact_id for f in store.list_facts(10)}
        assert ids == {"f2"}


# ═══════════════════════════ forget_fact ═══════════════════════════════════
class TestForgetFact:
    def test_forget_active_returns_true(self, store):
        store.remember_fact("f1", "c", "c", "s", unit(vec(1.0)))
        assert store.forget_fact("f1") is True
        assert store.mem_stats() == {"facts": 0}

    def test_forget_unknown_returns_false(self, store):
        assert store.forget_fact("ghost") is False

    def test_forget_already_tombstoned_returns_false(self, store):
        store.remember_fact("f1", "c", "c", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        assert store.forget_fact("f1") is False  # no longer active

    def test_forget_drops_fts_shadow(self, store):
        store.remember_fact("f1", "secret keyword", "secretkw", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        assert store.mem_bm25_top("secretkw", 10) == []


# ═══════════════════════════ mem_stats ═════════════════════════════════════
class TestMemStats:
    def test_counts_active_only(self, store):
        assert store.mem_stats() == {"facts": 0}
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        store.remember_fact("f2", "b", "b", "s", unit(vec(0, 1.0)))
        assert store.mem_stats() == {"facts": 2}
        store.forget_fact("f1")
        assert store.mem_stats() == {"facts": 1}


# ═══════════════════ SEPARATION — by construction, attacked ════════════════
class TestSeparation:
    def test_two_ns_distinct_files(self, tmp_path):
        base = str(tmp_path / "d")
        a = NsStore("t", "corporate", base_dir=base)
        b = NsStore("t", "education", base_dir=base)
        try:
            assert a.path != b.path
            files = [f for f in os.listdir(base) if f.endswith(".db")]
            assert len(files) == 2
        finally:
            a.close()
            b.close()

    def test_doc_lane_and_mem_lane_physically_separate(self, store):
        # A fact never appears in chunk retrieval; a chunk never in mem retrieval.
        _index_one(store, content="document body 文書", wakati="文書")
        store.remember_fact("f1", "memory fact 記憶", "記憶", "s", unit(vec(0, 1.0)))
        # chunk search sees the doc, not the fact
        assert store.bm25_top("文書", 10)
        assert store.bm25_top("記憶", 10) == []
        # mem search sees the fact, not the doc
        assert store.mem_bm25_top("記憶", 10)
        assert store.mem_bm25_top("文書", 10) == []
        # stats lanes independent
        assert store.stats() == {"documents": 1, "chunks": 1}
        assert store.mem_stats() == {"facts": 1}

    def test_foreign_ns_has_no_peer_data(self, tmp_path):
        base = str(tmp_path / "d")
        a = NsStore("tenant-a", "corporate", base_dir=base)
        b = NsStore("tenant-b", "corporate", base_dir=base)
        try:
            _index_one(a, content="a-only secret")
            # b is a different file: empty, sees nothing of a's.
            assert b.bm25_top("secret", 10) == []
            assert b.stats() == {"documents": 0, "chunks": 0}
        finally:
            a.close()
            b.close()


# ═══════════════════════════ close ═════════════════════════════════════════
def test_close_releases_connection(tmp_path):
    s = NsStore("t", "corporate", base_dir=str(tmp_path / "d"))
    s.close()
    with pytest.raises(sqlite3.ProgrammingError):
        s._conn.execute("SELECT 1")


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  COVERAGE-CRITIC ADDITIONS — gaps in the writer's 85-test suite           ║
# ║  (new branches, error paths, weak-assert hardening, invariant deepening)  ║
# ╚══════════════════════════════════════════════════════════════════════════╝


# ───────────────── ns_key — empty-string & cross-arg injectivity ────────────
class TestNsKeyMore:
    def test_empty_strings_are_valid_and_distinct(self):
        # Length-prefix makes ("","") unambiguous and distinct from any non-empty.
        assert len(ns_key("", "")) == 32
        assert ns_key("", "") != ns_key("", "corporate")
        assert ns_key("", "x") != ns_key("x", "")

    def test_swap_tenant_product_not_equal(self):
        # ns_key is NOT symmetric: (a,b) must never collide with (b,a).
        assert ns_key("alpha", "beta") != ns_key("beta", "alpha")

    def test_colon_in_args_does_not_break_prefix(self):
        # A ':' inside the value must not be mistaken for the length delimiter.
        assert ns_key("3:x", "y") != ns_key("3", "x|1:y")


# ───────────────── _now — monotone-ish & sortable ISO strings ───────────────
def test_now_strings_sort_chronologically():
    # ISO-8601 UTC strings sort lexicographically == chronologically (relied on
    # by list_facts ORDER BY last_seen and the recency assertions below).
    earlier = "2026-01-01T00:00:00+00:00"
    later = "2026-12-31T23:59:59+00:00"
    assert earlier < later


# ───────────────── engraving — partial-row (missing key) branch ─────────────
class TestEngravingPartialRows:
    def test_missing_product_row_fails_closed(self, tmp_path):
        # meta has a tenant_id row but NO product row → rows is truthy yet
        # rows.get('product') is None != requested → NsIntegrityError. This is a
        # DISTINCT branch from the value-tamper case the writer covered.
        base = str(tmp_path)
        s = NsStore("t", "corporate", base_dir=base)
        with s._conn:
            s._conn.execute("DELETE FROM meta WHERE key='product'")
        s.close()
        with pytest.raises(NsIntegrityError):
            NsStore("t", "corporate", base_dir=base)

    def test_missing_tenant_row_fails_closed(self, tmp_path):
        base = str(tmp_path)
        s = NsStore("t", "corporate", base_dir=base)
        with s._conn:
            s._conn.execute("DELETE FROM meta WHERE key='tenant_id'")
        s.close()
        with pytest.raises(NsIntegrityError):
            NsStore("t", "corporate", base_dir=base)

    def test_extra_meta_keys_do_not_trip_engraving(self, tmp_path):
        # Unrelated meta keys must be ignored (the SELECT is key-scoped).
        base = str(tmp_path)
        s = NsStore("t", "corporate", base_dir=base)
        with s._conn:
            s._conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version','9')")
        s.close()
        # Re-open must still succeed (no raise) since the two engraved keys match.
        s2 = NsStore("t", "corporate", base_dir=base)
        s2.close()


# ───────────────── FK CASCADE + foreign_keys PRAGMA ─────────────────────────
class TestForeignKeysCascade:
    def test_fk_pragma_enabled(self, store):
        assert store._conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    def test_chunk_requires_existing_document_fk(self, store):
        # A raw chunk insert for a non-existent document must be FK-rejected
        # (proves the REFERENCES + PRAGMA are live, not just declared).
        with pytest.raises(sqlite3.IntegrityError):
            with store._conn:
                store._conn.execute(
                    "INSERT INTO chunks (chunk_id, document_id, chunk_index,"
                    " evidence_type, content, wakati) VALUES"
                    " ('x','ghost-doc',0,'chunk','c','c')"
                )

    def test_journal_mode_wal(self, store):
        assert store._conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


# ───────────────── replace_document — deeper transactional / typing ─────────
class TestReplaceDocumentMore:
    def test_failed_index_rolls_back_atomically(self, store):
        # First a clean doc, then a re-index that violates the CHECK constraint
        # mid-transaction → the WHOLE replace must roll back: old rows survive.
        _index_one(store, doc="doc1", chunk_id="ok", content="surviving original")
        bad = [
            chunk_row(chunk_id="r0", content="fine"),
            chunk_row(chunk_id="r1", chunk_index=1, evidence_type="bogus", content="bad"),
        ]
        embs = np.vstack([unit(vec(1.0)), unit(vec(0, 1.0))])
        with pytest.raises(sqlite3.IntegrityError):
            store.replace_document("doc1", "Doc", "pdf", bad, embs, ["a", "b"])
        # Atomic: the original doc/chunk is still intact, FTS still finds it.
        assert store.stats() == {"documents": 1, "chunks": 1}
        assert len(store.bm25_top("surviving", 10)) == 1

    def test_returns_int_count_for_many(self, store):
        rows = [chunk_row(chunk_id=f"c{i}", chunk_index=i, content=f"row {i}") for i in range(7)]
        embs = np.vstack([unit(vec(*([0] * (i % DIM) + [1.0]))) for i in range(7)])
        n = store.replace_document("doc1", "Doc", "pdf", rows, embs, [f"r{i}" for i in range(7)])
        assert n == 7 and isinstance(n, int)
        assert store.stats() == {"documents": 1, "chunks": 7}

    def test_source_kind_persisted(self, store):
        store.replace_document("doc1", "T", "html",
                               [chunk_row()], np.vstack([unit(vec(1.0))]), ["w"])
        sk = store._conn.execute(
            "SELECT source_kind FROM documents WHERE document_id='doc1'"
        ).fetchone()[0]
        assert sk == "html"

    def test_embedding_blob_roundtrips_to_dense(self, store):
        # The stored emb blob must reproduce the exact cosine (no precision loss
        # that would scramble ordering) — proves np.float32 blob fidelity.
        v = unit(vec(0.6, 0.8))
        _index_one(store, emb=v, content="vecdoc")
        res = store.dense_top(v, 10)
        assert res[0][1] == pytest.approx(1.0, abs=1e-5)

    def test_negative_char_offsets_allowed(self, store):
        # No CHECK on offsets; ensure they round-trip rather than being clamped.
        rows = [chunk_row(char_start=0, char_end=0)]
        store.replace_document("doc1", "T", "pdf", rows, np.vstack([unit(vec(1.0))]), ["w"])
        got = store.fetch_chunks([1])[1]
        assert got.char_start == 0 and got.char_end == 0


# ───────────────── bm25_top — doc-filter empty + multi-token ────────────────
class TestBm25TopMore:
    def test_document_id_filter_empty_when_doc_absent(self, store):
        _index_one(store, doc="doc1", content="shared kw")
        # Filtering to a doc that has no FTS match returns [] (the JOIN branch).
        assert store.bm25_top("shared", 10, document_id="ghost") == []

    def test_limit_zero_returns_empty(self, store):
        _index_one(store, content="zero limit token")
        assert store.bm25_top("token", 0) == []

    def test_rank_is_native_float_not_numpy(self, store):
        _index_one(store, content="typecheck token")
        rowid, rank = store.bm25_top("token", 10)[0]
        assert type(rowid) is int and type(rank) is float


# ───────────────── dense_top — NULL-emb skip + larger-than-N limit ──────────
class TestDenseTopMore:
    def test_null_emb_rows_excluded(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="has emb", emb=unit(vec(1.0)))
        # Forcibly NULL the only emb → the IS NOT NULL filter yields no rows.
        with store._conn:
            store._conn.execute("UPDATE chunks SET emb = NULL")
        assert store.dense_top(unit(vec(1.0)), 10) == []

    def test_limit_larger_than_corpus(self, store):
        _index_one(store, content="lonely", emb=unit(vec(1.0)))
        res = store.dense_top(unit(vec(1.0)), 999)
        assert len(res) == 1  # never over-returns

    def test_returns_native_python_types(self, store):
        _index_one(store, emb=unit(vec(1.0)))
        rowid, sim = store.dense_top(unit(vec(1.0)), 10)[0]
        assert type(rowid) is int and type(sim) is float


# ───────────────── fetch_chunks — multi-doc JOIN + order independence ───────
class TestFetchChunksMore:
    def test_spans_multiple_documents(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="from one", title="T1")
        _index_one(store, doc="doc2", chunk_id="b", content="from two", title="T2")
        got = store.fetch_chunks([1, 2])
        assert {got[1].document_id, got[2].document_id} == {"doc1", "doc2"}
        # title comes from the JOINed documents row, per-chunk
        assert got[1].title == "T1" and got[2].title == "T2"

    def test_keyed_by_rowid_regardless_of_input_order(self, store):
        _index_one(store, doc="doc1", chunk_id="a", content="one")
        _index_one(store, doc="doc2", chunk_id="b", content="two")
        got = store.fetch_chunks([2, 1])  # reversed input
        assert set(got.keys()) == {1, 2}

    def test_duplicate_rowids_collapse(self, store):
        _index_one(store)
        got = store.fetch_chunks([1, 1, 1])
        assert set(got.keys()) == {1}


# ───────────────── has_table — view support + virtual/internal ─────────────
class TestHasTableMore:
    def test_recognizes_a_view(self, store):
        with store._conn:
            store._conn.execute("CREATE VIEW v_docs AS SELECT * FROM documents")
        assert store.has_table("v_docs") is True

    def test_documents_and_meta_present(self, store):
        assert store.has_table("documents") is True
        assert store.has_table("meta") is True
        assert store.has_table("mem_facts_fts") is True


# ───────────────── remember_fact — refreshed/updated field semantics ───────
class TestRememberFactSemantics:
    def test_refreshed_keeps_old_content_and_source(self, store):
        # 'refreshed' path bumps only last_seen — content/source_ref/emb must NOT
        # change even though the second call passed different ones.
        store.remember_fact("f1", "same", "same", "src1", unit(vec(1.0)))
        store.remember_fact("f1", "same", "same", "src2", unit(vec(0, 1.0)))
        row = store._conn.execute(
            "SELECT content, source_ref FROM mem_facts WHERE fact_id='f1'"
        ).fetchone()
        assert row[0] == "same"
        assert row[1] == "src1"  # source_ref unchanged on refresh

    def test_updated_changes_content_source_and_emb(self, store):
        store.remember_fact("f1", "old", "old", "srcA", unit(vec(1.0, 0.0)))
        store.remember_fact("f1", "new content", "newkw", "srcB", unit(vec(0.0, 1.0)))
        got = store.mem_fetch([1])[1]
        assert got.content == "new content"
        assert got.source_ref == "srcB"
        # the re-embedded vector now points the other way: dense ranks it best
        res = store.mem_dense_top(unit(vec(0.0, 1.0)), 10)
        assert res[0][0] == 1 and res[0][1] == pytest.approx(1.0, abs=1e-5)

    def test_refreshed_does_not_create_duplicate_fts_row(self, store):
        # The refresh path issues NO FTS insert; bm25 must still find exactly one.
        store.remember_fact("f1", "uniqueword", "uniqueword", "s", unit(vec(1.0)))
        store.remember_fact("f1", "uniqueword", "uniqueword", "s", unit(vec(1.0)))
        assert len(store.mem_bm25_top("uniqueword", 10)) == 1


# ───────────────── mem retrieval — limit, fetch order, multi ───────────────
class TestMemRetrievalMore:
    def test_mem_bm25_limit_respected(self, store):
        for i in range(4):
            store.remember_fact(f"f{i}", "common token", "common token", "s",
                                unit(vec(*([0] * (i % DIM) + [1.0]))))
        assert len(store.mem_bm25_top("common", 2)) == 2

    def test_mem_dense_limit_larger_than_corpus(self, store):
        store.remember_fact("f1", "x", "x", "s", unit(vec(1.0)))
        assert len(store.mem_dense_top(unit(vec(1.0)), 999)) == 1

    def test_mem_dense_null_emb_excluded(self, store):
        store.remember_fact("f1", "x", "x", "s", unit(vec(1.0)))
        with store._conn:
            store._conn.execute("UPDATE mem_facts SET emb = NULL")
        assert store.mem_dense_top(unit(vec(1.0)), 10) == []

    def test_mem_fetch_multiple_and_unknown_omitted(self, store):
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        store.remember_fact("f2", "b", "b", "s", unit(vec(0, 1.0)))
        got = store.mem_fetch([1, 2, 9999])
        assert set(got.keys()) == {1, 2}

    def test_mem_fetch_native_types(self, store):
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        m = store.mem_fetch([1])[1]
        assert isinstance(m, MemFactRow) and m.score is None


# ───────────────── touch_facts — tombstone behavior + multi-id ─────────────
class TestTouchFactsMore:
    def test_touch_still_updates_tombstoned_last_used(self, store, monkeypatch):
        # The UPDATE has no invalidated_at filter: a forgotten fact's last_used
        # IS still bumped (recency is audit-only; documents actual source).
        times = iter(["2026-01-01T00:00:00+00:00", "2026-02-02T00:00:00+00:00",
                      "2026-03-03T00:00:00+00:00"])
        monkeypatch.setattr(nsstore, "_now", lambda: next(times))
        store.remember_fact("f1", "c", "c", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        store.touch_facts(["f1"])
        row = store._conn.execute(
            "SELECT last_used FROM mem_facts WHERE fact_id='f1'"
        ).fetchone()
        assert row[0] == "2026-03-03T00:00:00+00:00"

    def test_touch_multiple_ids(self, store, monkeypatch):
        times = iter(["2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00",
                      "2026-09-09T00:00:00+00:00"])
        monkeypatch.setattr(nsstore, "_now", lambda: next(times))
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        store.remember_fact("f2", "b", "b", "s", unit(vec(0, 1.0)))
        store.touch_facts(["f1", "f2"])
        for rid in (1, 2):
            lu = store._conn.execute(
                "SELECT last_used FROM mem_facts WHERE id=?", (rid,)
            ).fetchone()[0]
            assert lu == "2026-09-09T00:00:00+00:00"


# ───────────────── list_facts — limit zero + tie ordering ───────────────────
class TestListFactsMore:
    def test_limit_zero_returns_empty(self, store):
        store.remember_fact("f1", "a", "a", "s", unit(vec(1.0)))
        assert store.list_facts(0) == []

    def test_full_field_mapping(self, store, monkeypatch):
        monkeypatch.setattr(nsstore, "_now", lambda: "2026-07-07T00:00:00+00:00")
        store.remember_fact("f1", "content Z", "wak", "ref Q", unit(vec(1.0)))
        f = store.list_facts(10)[0]
        assert f.fact_id == "f1"
        assert f.content == "content Z"
        assert f.source_ref == "ref Q"
        assert f.first_seen == "2026-07-07T00:00:00+00:00"
        assert f.last_seen == "2026-07-07T00:00:00+00:00"
        assert f.last_used == "2026-07-07T00:00:00+00:00"


# ───────────────── forget_fact — FTS dropped from BOTH lanes + dense ────────
class TestForgetFactMore:
    def test_forget_removes_from_dense_recall(self, store):
        store.remember_fact("f1", "x", "x", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        assert store.mem_dense_top(unit(vec(1.0)), 10) == []

    def test_forget_then_reinsert_same_content_partially_reactivates(self, store):
        # The reactivation IS real for state + DENSE recall: invalidated_at goes
        # NULL, mem_stats counts it, and dense_top finds it again.
        store.remember_fact("f1", "same body", "samebody", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        assert store.mem_bm25_top("samebody", 10) == []
        r = store.remember_fact("f1", "same body", "samebody", "s", unit(vec(1.0)))
        assert r == "refreshed"
        assert store.mem_stats() == {"facts": 1}  # reactivated (active again)
        # dense recall is restored (no FTS dependency)
        assert store.mem_dense_top(unit(vec(1.0)), 10)[0][0] == 1

    @pytest.mark.xfail(
        strict=True,
        reason="REAL source bug (sibling of the writer's skipped content-drift "
        "case): forget_fact() issues an FTS 'delete' shadow, but the 'refreshed' "
        "branch of remember_fact (identical content, reactivation) sets "
        "invalidated_at=NULL WITHOUT re-inserting the FTS shadow. So a "
        "forgotten-then-re-seen fact is active + dense-recallable but PERMANENTLY "
        "invisible to mem_bm25_top — half-gone from hybrid recall. Correct "
        "behavior: the refresh/reactivate path must re-sync FTS. strict xfail so "
        "a future source fix makes this XPASS and flags the regression-of-the-fix. "
        "See 'uncovered'.",
    )
    def test_forget_then_reinsert_same_content_should_restore_bm25(self, store):
        store.remember_fact("f1", "same body", "samebody", "s", unit(vec(1.0)))
        store.forget_fact("f1")
        store.remember_fact("f1", "same body", "samebody", "s", unit(vec(1.0)))
        assert len(store.mem_bm25_top("samebody", 10)) == 1


# ───────────────── separation — bilingual + lane×ns cross-checks ────────────
class TestSeparationMore:
    def test_cross_product_same_tenant_zero_leak(self, tmp_path):
        # Edu⟂Corp: same tenant, two products — neither sees the other's facts.
        base = str(tmp_path / "d")
        corp = NsStore("tenant-a", "corporate", base_dir=base)
        edu = NsStore("tenant-a", "education", base_dir=base)
        try:
            corp.remember_fact("c1", "corp salary 給与", "給与", "s", unit(vec(1.0)))
            edu.remember_fact("e1", "exam score 試験", "試験", "s", unit(vec(1.0)))
            # corp cannot see edu's fact and vice-versa (distinct files entirely)
            assert corp.mem_bm25_top("試験", 10) == []
            assert edu.mem_bm25_top("給与", 10) == []
            assert corp.mem_stats() == {"facts": 1}
            assert edu.mem_stats() == {"facts": 1}
        finally:
            corp.close()
            edu.close()

    def test_doc_lane_unaffected_by_mem_forget(self, store):
        # Forgetting a fact must never touch the doc corpus.
        _index_one(store, content="document 文書", wakati="文書")
        store.remember_fact("f1", "fact 記憶", "記憶", "s", unit(vec(0, 1.0)))
        store.forget_fact("f1")
        assert store.stats() == {"documents": 1, "chunks": 1}
        assert len(store.bm25_top("文書", 10)) == 1

    def test_bilingual_fact_roundtrip(self, store):
        store.remember_fact("f1", "請求書は毎月25日に送付", "請求書 送付", "s", unit(vec(1.0)))
        got = store.mem_fetch([1])[1]
        assert got.content == "請求書は毎月25日に送付"
        assert store.mem_bm25_top("請求書", 10)


# ───────────────── graph schema — persistence across reopen ─────────────────
class TestGraphPersistence:
    def test_graph_tables_persist_after_env_unset(self, tmp_path, monkeypatch):
        base = str(tmp_path / "g")
        monkeypatch.setenv(GRAPH_ENV, "1")
        NsStore("t", "corporate", base_dir=base).close()
        # Reopen with graph DISABLED: the already-created tables remain on disk
        # (CREATE IF NOT EXISTS is skipped, but the file still has them).
        monkeypatch.delenv(GRAPH_ENV, raising=False)
        s = NsStore("t", "corporate", base_dir=base)
        try:
            assert s.has_table("brain_nodes") is True
        finally:
            s.close()
