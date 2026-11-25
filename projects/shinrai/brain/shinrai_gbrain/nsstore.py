"""The ns-gated chunk store — separation by CONSTRUCTION (sacred invariant #3).

ONE SQLite file per (tenant × product). The path is derived from a
length-prefixed SHA-256 of the pair — injective, so no two distinct
namespaces can ever map to one file (the sessionKey trick: a naive
``f"{tenant}|{product}"`` join would let tenant ``"a|corporate"`` collide
with tenant ``"a"``). On every open the requested ns is re-verified against
the tenant/product ENGRAVED into the file's ``meta`` table at creation —
a swapped/restored/corrupted file for the wrong ns fails closed.

A ``NsStore`` therefore has no cross-ns statement to get wrong: there is no
other tenant's data in the file at all.

FTS5: external-content table over ``chunks.wakati`` (the Sudachi shadow
column). Sync is manual and lives ONLY in this module: chunk delete always
issues the matching ``'delete'`` insert before the row goes away.

Vectors: float32 L2-normalized BLOBs in the row; dense search is a numpy
dot over the ns matrix. SME-scale ceiling (~10^5 chunks/ns) documented in
GBRAIN-PLAN §1 — honest, not silent.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from shinrai_gbrain.embedding_registry import active_embedding_model

# Dense search reads vectors this many rows at a time (2,048 x 1024 float32 = 8 MB). Measured 2026-11-08: reading a whole
# namespace at once (17,722 vectors, the operator's mailbox) took ~145 MB per search, more when searches overlapped, and the
# process kept the high-water mark — 611 MB on a laptop with 1 GB free.
DENSE_BATCH_ROWS = 2048


def top_k_by_dot(fetch_batch, query: np.ndarray, limit: int) -> list[tuple[int, float]]:
    """The ``limit`` best (rowid, dot) pairs over rows ``(rowid, float32 bytes)`` read batch by batch from ``fetch_batch()``
    (an empty batch ends the read). Best first; ties keep the order the rows were read in — the same answer a full sort gives,
    without ever holding more than one batch plus the current best ``limit`` rows."""
    q = query.astype(np.float32)
    best_ids = np.empty(0, dtype=np.int64)
    best_sims = np.empty(0, dtype=np.float32)
    best_pos = np.empty(0, dtype=np.int64)
    seen = 0
    while True:
        rows = fetch_batch()
        if not rows:
            break
        ids = np.fromiter((r[0] for r in rows), dtype=np.int64, count=len(rows))
        sims = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows]) @ q
        pos = np.arange(seen, seen + len(rows), dtype=np.int64)
        seen += len(rows)
        if limit <= 0:
            continue
        ids = np.concatenate([best_ids, ids])
        sims = np.concatenate([best_sims, sims.astype(np.float32)])
        pos = np.concatenate([best_pos, pos])
        keep = np.lexsort((pos, -sims))[:limit]  # best score first, then read order
        best_ids, best_sims, best_pos = ids[keep], sims[keep], pos[keep]
    return [(int(i), float(s)) for i, s in zip(best_ids, best_sims)]


GRAPH_ENV = "SHINRAI_GBRAIN_GRAPH"
DATA_ENV = "SHINRAI_GBRAIN_DATA"
DEFAULT_DATA_DIR = "./.dev-data/gbrain"

# One lock per ns file (process-wide): SQLite serializes writers anyway, but
# the doc-replace transaction + FTS sync must never interleave with another
# writer in THIS process holding the same connection pattern.
_ns_locks: dict[str, threading.Lock] = {}
_ns_locks_guard = threading.Lock()
# Stage 6.2: IN (...) cap so a malformed document_ids list cannot balloon a query. 200 (was 16) since /search takes
# a caller's list (a Corporate project's documents); /search refuses a longer list rather than letting this trim it.
_DOC_IDS_MAX = 200
MAX_SEARCH_DOC_IDS = _DOC_IDS_MAX


class NsIntegrityError(Exception):
    """The on-disk file's engraved ns does not match the requested ns."""


def _json_object(raw: object) -> dict | None:
    """Fail-soft JSON object (identity / chunk meta). Malformed → None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalized_doc_ids(
    document_id: str | None,
    document_ids: list[str] | None,
) -> list[str] | None:
    """None = unrestricted. [] = match nothing. else = ids to keep.

    ``document_id`` wins when both are set (the /search body filter).
    """
    if document_id is not None:
        return [document_id]
    if document_ids is None:
        return None
    out: list[str] = []
    seen: set[str] = set()
    for did in document_ids:
        if not isinstance(did, str) or not did.strip() or did in seen:
            continue
        seen.add(did)
        out.append(did)
        if len(out) >= _DOC_IDS_MAX:
            break
    return out


def ns_key(tenant_id: str, product: str) -> str:
    """Injective (length-prefixed) digest naming the ns file."""
    material = f"{len(tenant_id)}:{tenant_id}|{len(product)}:{product}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def data_dir() -> str:
    return os.environ.get(DATA_ENV) or DEFAULT_DATA_DIR


def graph_enabled() -> bool:
    return os.environ.get(GRAPH_ENV, "") == "1"


@dataclass
class ChunkRow:
    chunk_id: str
    document_id: str
    title: str
    chunk_index: int
    evidence_type: str
    table_index: int | None
    content: str
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    bbox: list[float] | None
    # Document-first RAG (Stage 4): the deterministic heading section this chunk
    # belongs to. section_id is document-local (e.g. "s3"); section_path is the
    # denormalized display/citation trail. Both NULL for pre-migration chunks,
    # table rows, and unstructured formats — identical behavior when absent.
    section_id: str | None = None
    section_path: str | None = None
    source_kind: str | None = None
    # Stage 1: retrieval_text is what dense/BM25/rerank see; primary_content is
    # the clean cited span. Both NULL on pre-migration rows → fall back to content.
    retrieval_text: str | None = None
    primary_content: str | None = None
    # Stage 5.2: table-row / block metadata (row_label lives here, never in
    # cited content). NULL on pre-migration rows.
    meta: dict | None = None
    # Copied from documents.identity at fetch (not a chunks column).
    identity: dict | None = None
    # Stage 3.4: ingest-time LLM situating sentence. Index-time only; baked
    # into retrieval_text and never stored as its own column or cited.
    retrieval_prefix: str | None = None


@dataclass
class SectionRow:
    """One node of a document's heading tree (Stage 4). Document-local
    ``section_id`` + ``parent_id``; ``char_start``/``char_end`` are NESTED
    (a parent spans its children) — the primitive Stage 5 parent-expansion and
    section-scoped retrieval build on. No bbox: a section is prose scoping,
    never a rectangle (TRUST law)."""

    section_id: str
    parent_id: str | None
    level: int
    heading: str
    section_path: str
    char_start: int
    char_end: int
    page_start: int | None = None
    page_end: int | None = None


@dataclass
class MemFactRow:
    """A durable per-(tenant×product) semantic memory fact (memory v2 / M-A).

    Lives in its OWN lane (``mem_facts``) — never in ``chunks`` — so doc-RAG and
    the Brain console can never surface a memory fact, and the live document
    corpus needs no migration. Separation is still by construction: the row sits
    in the ns-engraved file like everything else.
    """
    fact_id: str
    content: str
    source_ref: str
    first_seen: str
    last_seen: str
    last_used: str
    score: float | None = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'text',
    chunk_count INTEGER NOT NULL DEFAULT 0,
    indexed_at  TEXT NOT NULL,
    identity    TEXT,
    quality     TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
    id            INTEGER PRIMARY KEY,
    chunk_id      TEXT NOT NULL UNIQUE,
    document_id   TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_index   INTEGER NOT NULL,
    evidence_type TEXT NOT NULL CHECK (evidence_type IN ('chunk','table')),
    table_index   INTEGER,
    content       TEXT NOT NULL,
    wakati        TEXT NOT NULL,
    char_start    INTEGER NOT NULL DEFAULT 0,
    char_end      INTEGER NOT NULL DEFAULT 0,
    page_start    INTEGER NOT NULL DEFAULT 1,
    page_end      INTEGER NOT NULL DEFAULT 1,
    bbox          TEXT,
    section_id    TEXT,
    section_path  TEXT,
    retrieval_text  TEXT,
    primary_content TEXT,
    meta          TEXT,
    emb           BLOB
);
CREATE INDEX IF NOT EXISTS chunks_by_doc ON chunks (document_id, chunk_index);
-- NB: the (document_id, section_id) index is created in _migrate_section_columns,
-- AFTER the section_id column is guaranteed present — a pre-Stage-4 file only
-- grows that column at migration time, so indexing it here would crash on open.
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    wakati,
    content='chunks',
    content_rowid='id'
);
-- Document-first RAG (Stage 4): the deterministic heading tree per document.
-- Separation stays by construction (it lives in the ns-engraved file); NULL
-- sections for pre-migration / unstructured docs = identical behavior.
CREATE TABLE IF NOT EXISTS sections (
    document_id  TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    section_id   TEXT NOT NULL,
    parent_id    TEXT,
    level        INTEGER NOT NULL DEFAULT 1,
    heading      TEXT NOT NULL DEFAULT '',
    section_path TEXT NOT NULL DEFAULT '',
    char_start   INTEGER NOT NULL DEFAULT 0,
    char_end     INTEGER NOT NULL DEFAULT 0,
    page_start   INTEGER,
    page_end     INTEGER,
    PRIMARY KEY (document_id, section_id)
);
"""

# Memory v2 (M-A) — the semantic-memory lane. A standalone table (NOT a row in
# ``chunks``, which is CHECK-constrained to ('chunk','table') and holds the live
# doc corpus): durable tenant facts get their own FTS5 + dense vectors so recall
# reuses the same Sudachi-FTS5 + bge-m3 RRF + reranker stack as doc retrieval,
# while doc-RAG/Brain-console search can never see a fact. ``invalidated_at`` is a
# soft tombstone — a forgotten fact is excluded from recall but kept for audit.
_MEM_SCHEMA = """
CREATE TABLE IF NOT EXISTS mem_facts (
    id             INTEGER PRIMARY KEY,
    fact_id        TEXT NOT NULL UNIQUE,
    content        TEXT NOT NULL,
    wakati         TEXT NOT NULL,
    source_ref     TEXT NOT NULL DEFAULT '',
    first_seen     TEXT NOT NULL,
    last_seen      TEXT NOT NULL,
    last_used      TEXT NOT NULL,
    invalidated_at TEXT,
    emb            BLOB
);
CREATE INDEX IF NOT EXISTS mem_facts_active ON mem_facts (invalidated_at, last_seen DESC);
CREATE VIRTUAL TABLE IF NOT EXISTS mem_facts_fts USING fts5(
    wakati,
    content='mem_facts',
    content_rowid='id'
);
"""

# Bi-temporal graph DDL (Graphiti pattern §1.3) — DDL ONLY in v1; the
# extraction queue is a later step, gated on the golden eval (founder #3).
_GRAPH_SCHEMA = """
CREATE TABLE IF NOT EXISTS brain_nodes (
    node_id    TEXT PRIMARY KEY,
    node_type  TEXT NOT NULL,
    name       TEXT NOT NULL,
    norm_key   TEXT NOT NULL,
    attrs      TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS brain_nodes_norm ON brain_nodes (node_type, norm_key);
CREATE TABLE IF NOT EXISTS brain_edges (
    edge_id    TEXT PRIMARY KEY,
    src_id     TEXT NOT NULL REFERENCES brain_nodes(node_id),
    dst_id     TEXT NOT NULL REFERENCES brain_nodes(node_id),
    edge_type  TEXT NOT NULL,
    fact       TEXT NOT NULL DEFAULT '',
    episode_id TEXT,
    source     TEXT NOT NULL DEFAULT 'document',
    valid_at   TEXT,
    invalid_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS brain_edges_src ON brain_edges (src_id, edge_type);
CREATE INDEX IF NOT EXISTS brain_edges_dst ON brain_edges (dst_id, edge_type);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class NsStore:
    """All operations are confined to ONE namespace file by construction."""

    def __init__(
        self,
        tenant_id: str,
        product: str,
        base_dir: str | None = None,
        embedding_model: str | None = None,
    ):
        self.tenant_id = tenant_id
        self.product = product
        self.embedding_model = (embedding_model or active_embedding_model()).strip() or active_embedding_model()
        base = base_dir or data_dir()
        os.makedirs(base, mode=0o700, exist_ok=True)
        self.path = os.path.join(base, f"ns-{ns_key(tenant_id, product)}.db")
        with _ns_locks_guard:
            self._lock = _ns_locks.setdefault(self.path, threading.Lock())
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        # Single-writer is SQLite's one real ceiling (DB deep-research 2026-06-15
        # confirmed STAY-ON-SQLITE for SHINRAI's air-gapped per-ns profile). busy_timeout
        # makes a reader/WAL-checkpoint contend-then-wait instead of raising SQLITE_BUSY —
        # matches the Core BE (shinraiDb.ts). Read-dominant RAG load covers the per-ns write mix.
        # It MUST be set FIRST: the WAL-mode switch + schema pragmas below also take a
        # lock, so without a busy_timeout in effect a concurrent open (grounding +
        # memory-recall fire together) raises "database is locked" immediately. Env-
        # tunable for slow/CPU boxes where an index write holds the lock longer.
        busy_ms = int(os.environ.get("SHINRAI_GBRAIN_BUSY_TIMEOUT_MS", "15000") or "15000")
        self._conn.execute(f"PRAGMA busy_timeout = {busy_ms}")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.executescript(_MEM_SCHEMA)
            if graph_enabled():
                self._conn.executescript(_GRAPH_SCHEMA)
            self._migrate_section_columns()
            self._migrate_retrieval_columns()
            self._verify_engraving()

    def _migrate_section_columns(self) -> None:
        """Additive migration (Stage 4): a pre-Stage-4 ns file already has a
        ``chunks`` table, so ``CREATE TABLE IF NOT EXISTS`` above skipped the new
        ``section_id``/``section_path`` columns. Add them here — idempotent
        (checked against PRAGMA), a no-op for freshly-created files. The
        ``sections`` table itself is created by the schema (IF NOT EXISTS)."""
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(chunks)").fetchall()}
        if "section_id" not in cols:
            self._conn.execute("ALTER TABLE chunks ADD COLUMN section_id TEXT")
        if "section_path" not in cols:
            self._conn.execute("ALTER TABLE chunks ADD COLUMN section_path TEXT")
        # Safe now: section_id is guaranteed to exist (new file via CREATE, old
        # file via the ALTER above).
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS chunks_by_section ON chunks (document_id, section_id)"
        )

    def _migrate_retrieval_columns(self) -> None:
        """Additive Stage 1/4 columns. A pre-migration ns file already has
        ``chunks``/``documents``, so CREATE TABLE IF NOT EXISTS skipped them.
        Idempotent via PRAGMA. ``retrieval_text IS NULL`` → callers fall back
        to ``content`` (today's behavior)."""
        chunk_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(chunks)").fetchall()}
        for col in ("retrieval_text", "primary_content", "meta"):
            if col not in chunk_cols:
                self._conn.execute(f"ALTER TABLE chunks ADD COLUMN {col} TEXT")
        doc_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(documents)").fetchall()}
        if "identity" not in doc_cols:
            self._conn.execute("ALTER TABLE documents ADD COLUMN identity TEXT")
        if "quality" not in doc_cols:
            self._conn.execute("ALTER TABLE documents ADD COLUMN quality TEXT")

    # ── ns engraving (file-swap defense) ─────────────────────────────────────
    def _verify_engraving(self) -> None:
        rows = dict(
            self._conn.execute(
                "SELECT key, value FROM meta WHERE key IN ('tenant_id','product')"
            ).fetchall()
        )
        if not rows:
            self._conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                [("tenant_id", self.tenant_id), ("product", self.product)],
            )
            return
        if rows.get("tenant_id") != self.tenant_id or rows.get("product") != self.product:
            raise NsIntegrityError(
                "ns file engraving mismatch — refusing to open (fail-closed)"
            )

    def _ensure_embedding_profile_locked(self, dim: int) -> None:
        """Engrave one vector-space profile per namespace.

        Dense vectors from different embedding models or dimensions are not
        comparable. Mixing them would silently corrupt retrieval; fail closed
        instead and force an explicit reindex.
        """
        if dim <= 0:
            raise NsIntegrityError("embedding dimension must be positive")
        rows = dict(
            self._conn.execute(
                "SELECT key, value FROM meta WHERE key IN ('embedding_model','embedding_dim')"
            ).fetchall()
        )
        if "embedding_model" not in rows and "embedding_dim" not in rows:
            self._conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                [("embedding_model", self.embedding_model), ("embedding_dim", str(dim))],
            )
            return
        stored_model = rows.get("embedding_model", "")
        stored_dim = rows.get("embedding_dim", "")
        if stored_model != self.embedding_model or stored_dim != str(dim):
            raise NsIntegrityError(
                "embedding profile mismatch — reindex namespace before switching embeddings "
                f"(stored={stored_model}/{stored_dim}, requested={self.embedding_model}/{dim})"
            )

    def embedding_profile(self) -> dict[str, str | None]:
        with self._lock:
            rows = dict(
                self._conn.execute(
                    "SELECT key, value FROM meta WHERE key IN ('embedding_model','embedding_dim')"
                ).fetchall()
            )
        return {"model": rows.get("embedding_model"), "dim": rows.get("embedding_dim")}

    def close(self) -> None:
        self._conn.close()

    # ── indexing ─────────────────────────────────────────────────────────────
    def replace_document(
        self,
        document_id: str,
        title: str,
        source_kind: str,
        rows: list[ChunkRow],
        embeddings: np.ndarray | None,
        wakati_texts: list[str],
        sections: list[SectionRow] | None = None,
        identity: dict | None = None,
        quality: dict | None = None,
    ) -> int:
        """Transactional idempotent re-index: the old document's rows (and
        their FTS entries + section tree) vanish and the new set lands, or
        nothing changes. ``embeddings`` row-aligns with ``rows`` (None = index
        without vectors is NOT allowed — the caller 503s honestly before
        reaching here). ``sections`` is additive (Stage 4): None/[] simply
        stores no section tree, and chunks keep whatever section_id they carry
        (typically None) — pre-Stage-4 behavior exactly. ``identity`` is the
        Stage-4 document card (JSON on ``documents``); None stores NULL.
        ``quality`` is the W2.4 honesty card; None stores NULL."""
        if embeddings is None or embeddings.shape[0] != len(rows):
            raise ValueError("embeddings must row-align with chunks (honest-fail upstream)")
        if len(wakati_texts) != len(rows):
            raise ValueError("wakati_texts must row-align with chunks")
        if embeddings.ndim != 2:
            raise ValueError("embeddings must be a 2D matrix")
        with self._lock, self._conn:
            self._ensure_embedding_profile_locked(int(embeddings.shape[1]))
            self._delete_doc_rows(document_id)
            self._conn.execute(
                "INSERT OR REPLACE INTO documents (document_id, title, source_kind, chunk_count, indexed_at, identity, quality)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    document_id,
                    title,
                    source_kind,
                    len(rows),
                    _now(),
                    json.dumps(identity, ensure_ascii=False) if identity else None,
                    json.dumps(quality, ensure_ascii=False) if quality else None,
                ),
            )
            for i, r in enumerate(rows):
                emb_blob = np.ascontiguousarray(embeddings[i], dtype=np.float32).tobytes()
                cur = self._conn.execute(
                    "INSERT INTO chunks (chunk_id, document_id, chunk_index, evidence_type,"
                    " table_index, content, wakati, char_start, char_end, page_start, page_end,"
                    " bbox, section_id, section_path, retrieval_text, primary_content, meta, emb)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        r.chunk_id,
                        document_id,
                        r.chunk_index,
                        r.evidence_type,
                        r.table_index,
                        r.content,
                        wakati_texts[i],
                        r.char_start,
                        r.char_end,
                        r.page_start,
                        r.page_end,
                        json.dumps(r.bbox) if r.bbox is not None else None,
                        r.section_id,
                        r.section_path,
                        r.retrieval_text,
                        r.primary_content,
                        json.dumps(r.meta, ensure_ascii=False) if r.meta else None,
                        emb_blob,
                    ),
                )
                self._conn.execute(
                    "INSERT INTO chunks_fts (rowid, wakati) VALUES (?, ?)",
                    (cur.lastrowid, wakati_texts[i]),
                )
            for s in sections or []:
                self._conn.execute(
                    "INSERT OR REPLACE INTO sections (document_id, section_id, parent_id, level,"
                    " heading, section_path, char_start, char_end, page_start, page_end)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        document_id,
                        s.section_id,
                        s.parent_id,
                        s.level,
                        s.heading,
                        s.section_path,
                        s.char_start,
                        s.char_end,
                        s.page_start,
                        s.page_end,
                    ),
                )
        return len(rows)

    def _delete_doc_rows(self, document_id: str) -> int:
        """FTS 'delete' sync MUST precede the row delete (external content)."""
        old = self._conn.execute(
            "SELECT id, wakati FROM chunks WHERE document_id = ?", (document_id,)
        ).fetchall()
        for rowid, wak in old:
            self._conn.execute(
                "INSERT INTO chunks_fts (chunks_fts, rowid, wakati) VALUES ('delete', ?, ?)",
                (rowid, wak),
            )
        self._conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        self._conn.execute("DELETE FROM sections WHERE document_id = ?", (document_id,))
        cur = self._conn.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
        return cur.rowcount

    def delete_document(self, document_id: str) -> int:
        with self._lock, self._conn:
            return self._delete_doc_rows(document_id)

    def document_quality(self, document_id: str) -> dict | None:
        """W2.4 honesty card. Missing / malformed → None (fail-soft)."""
        row = self._conn.execute(
            "SELECT quality FROM documents WHERE document_id = ?", (document_id,)
        ).fetchone()
        if not row:
            return None
        return _json_object(row[0])

    # ── retrieval primitives ─────────────────────────────────────────────────
    def bm25_top(
        self,
        match_expr: str,
        limit: int,
        document_id: str | None = None,
        char_range: tuple[int, int] | None = None,
        document_ids: list[str] | None = None,
    ) -> list[tuple[int, float]]:
        """(rowid, bm25_rank) best-first. bm25() is lower-is-better; we return
        it as-is — RRF consumes RANKS, never raw scores. ``char_range`` (Stage 5
        section scope) restricts to prose chunks whose char_start is in
        [lo, hi) — the section's nested span, so a parent scope includes its
        subsections. ``document_ids`` (Stage 6.2) is an IN-list; empty → no hits.
        """
        if not match_expr:
            return []
        ids = _normalized_doc_ids(document_id, document_ids)
        if ids is not None and not ids:
            return []
        where = ["chunks_fts MATCH ?"]
        params: list = [match_expr]
        need_join = ids is not None or char_range is not None
        joins = " JOIN chunks c ON c.id = f.rowid" if need_join else ""
        if ids is not None:
            qmarks = ",".join("?" for _ in ids)
            where.append(f"c.document_id IN ({qmarks})")
            params.extend(ids)
        if char_range is not None:
            where.append("c.evidence_type = 'chunk'")
            where.append("c.char_start >= ?")
            where.append("c.char_start < ?")
            params.extend([char_range[0], char_range[1]])
        sql = (
            f"SELECT f.rowid, bm25(chunks_fts) AS r FROM chunks_fts f{joins}"
            f" WHERE {' AND '.join(where)} ORDER BY r LIMIT ?"
        )
        params.append(limit)
        with self._lock:
            return [(int(a), float(b)) for a, b in self._conn.execute(sql, params).fetchall()]

    def dense_top(
        self,
        query_vec: np.ndarray,
        limit: int,
        document_id: str | None = None,
        char_range: tuple[int, int] | None = None,
        document_ids: list[str] | None = None,
    ) -> list[tuple[int, float]]:
        """(rowid, cosine) best-first via brute-force dot (vectors stored
        L2-normalized; the query vec is normalized by the caller). ``char_range``
        (Stage 5 section scope) restricts to prose chunks in [lo, hi).
        ``document_ids`` (Stage 6.2) is an IN-list; empty → no hits."""
        ids = _normalized_doc_ids(document_id, document_ids)
        if ids is not None and not ids:
            return []
        clauses = ["emb IS NOT NULL"]
        params: list = []
        if ids is not None:
            qmarks = ",".join("?" for _ in ids)
            clauses.append(f"document_id IN ({qmarks})")
            params.extend(ids)
        if char_range is not None:
            clauses.append("evidence_type = 'chunk'")
            clauses.append("char_start >= ?")
            clauses.append("char_start < ?")
            params.extend([char_range[0], char_range[1]])
        sql = "SELECT id, emb FROM chunks WHERE " + " AND ".join(clauses)
        with self._lock:
            cur = self._conn.execute(sql, params)
            return top_k_by_dot(lambda: cur.fetchmany(DENSE_BATCH_ROWS), query_vec, limit)

    def fetch_chunks(self, rowids: list[int]) -> dict[int, ChunkRow]:
        if not rowids:
            return {}
        qmarks = ",".join("?" for _ in rowids)
        with self._lock:
            rows = self._conn.execute(
                f"""SELECT c.id, c.chunk_id, c.document_id, d.title, c.chunk_index,
                           c.evidence_type, c.table_index, c.content, c.char_start,
                           c.char_end, c.page_start, c.page_end, c.bbox,
                           c.section_id, c.section_path, d.source_kind,
                           c.retrieval_text, c.primary_content, c.meta, d.identity
                    FROM chunks c JOIN documents d ON d.document_id = c.document_id
                    WHERE c.id IN ({qmarks})""",
                rowids,
            ).fetchall()
        out: dict[int, ChunkRow] = {}
        for r in rows:
            ident = _json_object(r[19])
            out[int(r[0])] = ChunkRow(
                chunk_id=r[1],
                document_id=r[2],
                title=r[3],
                chunk_index=int(r[4]),
                evidence_type=r[5],
                table_index=int(r[6]) if r[6] is not None else None,
                content=r[7],
                char_start=int(r[8]),
                char_end=int(r[9]),
                page_start=int(r[10]),
                page_end=int(r[11]),
                bbox=json.loads(r[12]) if r[12] is not None else None,
                section_id=r[13],
                section_path=r[14],
                source_kind=r[15],
                retrieval_text=r[16],
                primary_content=r[17],
                meta=_json_object(r[18]),
                identity=ident,
            )
        return out

    def sections_for_document(self, document_id: str) -> list[SectionRow]:
        """The heading tree of one document, reading order (by char_start).
        Empty for pre-migration / unstructured documents. Powers Stage-5
        parent expansion + section-scoped retrieval; ns-confined by
        construction."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT section_id, parent_id, level, heading, section_path,"
                " char_start, char_end, page_start, page_end FROM sections"
                " WHERE document_id = ? ORDER BY char_start, section_id",
                (document_id,),
            ).fetchall()
        return [
            SectionRow(
                section_id=r[0],
                parent_id=r[1],
                level=int(r[2]),
                heading=r[3],
                section_path=r[4],
                char_start=int(r[5]),
                char_end=int(r[6]),
                page_start=int(r[7]) if r[7] is not None else None,
                page_end=int(r[8]) if r[8] is not None else None,
            )
            for r in rows
        ]

    def fetch_section(self, document_id: str, section_id: str) -> SectionRow | None:
        """One section by id (Stage 5 — section-scope resolution + parent
        expansion). ``char_start``/``char_end`` are the NESTED span, so scoping
        or expanding to a section covers its subsections."""
        with self._lock:
            r = self._conn.execute(
                "SELECT section_id, parent_id, level, heading, section_path,"
                " char_start, char_end, page_start, page_end FROM sections"
                " WHERE document_id = ? AND section_id = ?",
                (document_id, section_id),
            ).fetchone()
        if r is None:
            return None
        return SectionRow(
            section_id=r[0],
            parent_id=r[1],
            level=int(r[2]),
            heading=r[3],
            section_path=r[4],
            char_start=int(r[5]),
            char_end=int(r[6]),
            page_start=int(r[7]) if r[7] is not None else None,
            page_end=int(r[8]) if r[8] is not None else None,
        )

    def chunks_in_range(self, document_id: str, lo: int, hi: int) -> list[str]:
        """Prose chunk contents whose char_start is in [lo, hi), reading order —
        the text of a section (+ its subsections) for parent expansion. Tables
        (char_start 0, no section) are excluded. ns-confined by construction."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT content FROM chunks WHERE document_id = ?"
                " AND evidence_type = 'chunk' AND char_start >= ? AND char_start < ?"
                " ORDER BY char_start, chunk_index",
                (document_id, lo, hi),
            ).fetchall()
        return [r[0] for r in rows]

    def chunks_for_document(self, document_id: str) -> list[str]:
        """The extracted-text spine for one document — clean ``primary_content``
        when present (no overlap tail), else ``content``. Ordered by
        ``char_start`` (source reading order). Used by the extracted-text path
        so Files preview is the text GBrain already holds, not overlap mash.
        ns-confined by construction: there is no other tenant's data here.

        ``table_row`` chunks are EXCLUDED. They are a retrieval projection of
        their parent table, not new source text: ingest keeps the parent chunk
        AND emits one child per row (table_rows.expand_table_row_chunks), and a
        child's char span points INTO the parent. Concatenating both replayed
        every row twice and the header once per row — on a small OCR'd table
        that was half the extracted text, which is what the reader sees in
        Files. Retrieval is untouched; only the human-readable spine changes.

        A page the vision model RE-READ (``source_lane: qwen9b`` chunks, added
        after the OCR because the OCR distrusted that page: handwriting, a poor
        scan) is shown as the vision model read it, and the OCR chunks of that
        page are left out of this view. Both are still indexed. Without this the
        tab opened on pages of OCR garbage and the readable text sat after all
        of it (the vision chunks' char spans start past the last OCR chunk).
        Because those spans are out of reading order, the view is ordered by
        PAGE first; chunks of one page keep source order, and a document whose
        chunks all say page 1 (docx, text) is ordered by span exactly as before."""
        return [text for _, text in self._spine(document_id)]

    def document_spine_rows(self, document_id: str) -> list[ChunkRow]:
        """The chunks of ``chunks_for_document``, as rows (same selection, same order): a short document handed to
        grounding whole, each chunk still citable on its own."""
        ids = [rid for rid, _ in self._spine(document_id)]
        rows = self.fetch_chunks(ids)
        return [rows[rid] for rid in ids if rid in rows]

    def _spine(self, document_id: str) -> list[tuple[int, str]]:
        """(row id, shown text) of a document's reading-order spine; see ``chunks_for_document``."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, COALESCE(NULLIF(trim(primary_content), ''), content),"
                "       page_start, page_end,"
                "       COALESCE(json_extract(meta, '$.source_lane'), '') = 'qwen9b'"
                " FROM chunks WHERE document_id = ?"
                "   AND COALESCE(json_extract(meta, '$.block_type'), '') <> 'table_row'"
                " ORDER BY page_start, char_start, chunk_index",
                (document_id,),
            ).fetchall()
        vision_pages = {r[2] for r in rows if r[4]}
        out: list[tuple[int, str]] = []
        for rid, text, p0, p1, is_vision in rows:
            if not text:
                continue
            # Hidden only when EVERY page the chunk covers was re-read: a chunk running into a page the vision model
            # never read carries that page's only text.
            if not is_vision and vision_pages and all(p in vision_pages for p in range(p0, max(p1, p0) + 1)):
                continue
            out.append((int(rid), text))
        return out

    def table_row_chunks(self, document_id: str, table_id: int) -> list[ChunkRow]:
        """Sibling ``table_row`` chunks for one table, ordered by ``row_index``.

        Neighbour expansion only — cited ``content`` is the raw row. ns-confined
        by construction (this file is one tenant×product).
        """
        with self._lock:
            ids = [
                int(r[0])
                for r in self._conn.execute(
                    "SELECT id FROM chunks WHERE document_id = ?",
                    (document_id,),
                ).fetchall()
            ]
        if not ids:
            return []
        by_id = self.fetch_chunks(ids)
        out: list[ChunkRow] = []
        for row in by_id.values():
            meta = row.meta if isinstance(row.meta, dict) else None
            if not meta or meta.get("block_type") != "table_row":
                continue
            tid = meta.get("table_id")
            if tid != table_id:
                continue
            out.append(row)

        def _row_index(row: ChunkRow) -> int:
            meta = row.meta if isinstance(row.meta, dict) else {}
            ri = meta.get("row_index")
            return ri if isinstance(ri, int) and not isinstance(ri, bool) else 10**9

        out.sort(key=lambda r: (_row_index(r), r.chunk_index))
        return out

    def stats(self) -> dict:
        with self._lock:
            docs = self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            chunks = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"documents": int(docs), "chunks": int(chunks)}

    def has_table(self, name: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?",
                (name,),
            ).fetchone()
        return row is not None

    # ── memory v2 lane (M-A) ─────────────────────────────────────────────────
    def remember_fact(
        self, fact_id: str, content: str, wakati: str, source_ref: str, emb: np.ndarray
    ) -> str:
        """Upsert one semantic fact (idempotent by ``fact_id``). The caller picks
        a stable content-derived ``fact_id`` so a re-summarized identical fact
        collapses instead of accumulating. Returns 'inserted' | 'refreshed' |
        'updated'. FTS sync (external content) is issued inline on every path."""
        emb_blob = np.ascontiguousarray(emb, dtype=np.float32).tobytes()
        dim = int(np.asarray(emb, dtype=np.float32).shape[0])
        now = _now()
        with self._lock, self._conn:
            self._ensure_embedding_profile_locked(dim)
            existing = self._conn.execute(
                "SELECT id, content FROM mem_facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()
            if existing is None:
                cur = self._conn.execute(
                    "INSERT INTO mem_facts (fact_id, content, wakati, source_ref,"
                    " first_seen, last_seen, last_used, invalidated_at, emb)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                    (fact_id, content, wakati, source_ref, now, now, now, emb_blob),
                )
                self._conn.execute(
                    "INSERT INTO mem_facts_fts (rowid, wakati) VALUES (?, ?)",
                    (cur.lastrowid, wakati),
                )
                return "inserted"
            rowid, old_content = int(existing[0]), existing[1]
            if old_content == content:
                # Seen again, unchanged: bump recency + reactivate if tombstoned.
                self._conn.execute(
                    "UPDATE mem_facts SET last_seen = ?, invalidated_at = NULL WHERE id = ?",
                    (now, rowid),
                )
                return "refreshed"
            # Content drift: re-embed + resync FTS (delete old shadow, insert new).
            self._conn.execute(
                "INSERT INTO mem_facts_fts (mem_facts_fts, rowid, wakati)"
                " SELECT 'delete', id, wakati FROM mem_facts WHERE id = ?",
                (rowid,),
            )
            self._conn.execute(
                "UPDATE mem_facts SET content = ?, wakati = ?, source_ref = ?,"
                " last_seen = ?, invalidated_at = NULL, emb = ? WHERE id = ?",
                (content, wakati, source_ref, now, emb_blob, rowid),
            )
            self._conn.execute(
                "INSERT INTO mem_facts_fts (rowid, wakati) VALUES (?, ?)", (rowid, wakati)
            )
            return "updated"

    def mem_bm25_top(self, match_expr: str, limit: int) -> list[tuple[int, float]]:
        """(rowid, bm25_rank) over ACTIVE facts only."""
        if not match_expr:
            return []
        sql = (
            "SELECT f.rowid, bm25(mem_facts_fts) AS r FROM mem_facts_fts f"
            " JOIN mem_facts m ON m.id = f.rowid"
            " WHERE mem_facts_fts MATCH ? AND m.invalidated_at IS NULL ORDER BY r LIMIT ?"
        )
        with self._lock:
            return [(int(a), float(b)) for a, b in self._conn.execute(sql, (match_expr, limit)).fetchall()]

    def mem_dense_top(self, query_vec: np.ndarray, limit: int) -> list[tuple[int, float]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT id, emb FROM mem_facts WHERE emb IS NOT NULL AND invalidated_at IS NULL"
            )
            return top_k_by_dot(lambda: cur.fetchmany(DENSE_BATCH_ROWS), query_vec, limit)

    def mem_fetch(self, rowids: list[int]) -> dict[int, MemFactRow]:
        if not rowids:
            return {}
        qmarks = ",".join("?" for _ in rowids)
        with self._lock:
            rows = self._conn.execute(
                f"""SELECT id, fact_id, content, source_ref, first_seen, last_seen, last_used
                    FROM mem_facts WHERE id IN ({qmarks}) AND invalidated_at IS NULL""",
                rowids,
            ).fetchall()
        return {
            int(r[0]): MemFactRow(
                fact_id=r[1], content=r[2], source_ref=r[3],
                first_seen=r[4], last_seen=r[5], last_used=r[6],
            )
            for r in rows
        }

    def touch_facts(self, fact_ids: list[str]) -> None:
        """Bump last_used on recalled facts (recency signal; never blocks recall)."""
        if not fact_ids:
            return
        now = _now()
        qmarks = ",".join("?" for _ in fact_ids)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE mem_facts SET last_used = ? WHERE fact_id IN ({qmarks})",
                [now, *fact_ids],
            )

    def list_facts(self, limit: int) -> list[MemFactRow]:
        """Active facts, most-recently-seen first (the FE 'what I remember' panel)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT fact_id, content, source_ref, first_seen, last_seen, last_used"
                " FROM mem_facts WHERE invalidated_at IS NULL ORDER BY last_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            MemFactRow(
                fact_id=r[0], content=r[1], source_ref=r[2],
                first_seen=r[3], last_seen=r[4], last_used=r[5],
            )
            for r in rows
        ]

    def forget_fact(self, fact_id: str) -> bool:
        """Soft-delete (tombstone) + drop the FTS shadow so it leaves recall.
        Returns True if an active fact was forgotten."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT id, wakati FROM mem_facts WHERE fact_id = ? AND invalidated_at IS NULL",
                (fact_id,),
            ).fetchone()
            if row is None:
                return False
            rowid, wak = int(row[0]), row[1]
            self._conn.execute(
                "INSERT INTO mem_facts_fts (mem_facts_fts, rowid, wakati) VALUES ('delete', ?, ?)",
                (rowid, wak),
            )
            self._conn.execute(
                "UPDATE mem_facts SET invalidated_at = ? WHERE id = ?", (_now(), rowid)
            )
            return True

    def mem_stats(self) -> dict:
        with self._lock:
            active = self._conn.execute(
                "SELECT COUNT(*) FROM mem_facts WHERE invalidated_at IS NULL"
            ).fetchone()[0]
        return {"facts": int(active)}
