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

GRAPH_ENV = "SHINRAI_GBRAIN_GRAPH"
DATA_ENV = "SHINRAI_GBRAIN_DATA"
DEFAULT_DATA_DIR = "./.dev-data/gbrain"

# One lock per ns file (process-wide): SQLite serializes writers anyway, but
# the doc-replace transaction + FTS sync must never interleave with another
# writer in THIS process holding the same connection pattern.
_ns_locks: dict[str, threading.Lock] = {}
_ns_locks_guard = threading.Lock()


class NsIntegrityError(Exception):
    """The on-disk file's engraved ns does not match the requested ns."""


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
    indexed_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_metadata (
    document_id TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY(document_id, key)
);
CREATE INDEX IF NOT EXISTS document_metadata_lookup ON document_metadata(key, value, document_id);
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
    emb           BLOB
);
CREATE INDEX IF NOT EXISTS chunks_by_doc ON chunks (document_id, chunk_index);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    wakati,
    content='chunks',
    content_rowid='id'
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
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        # Single-writer is SQLite's one real ceiling (DB deep-research 2026-06-15
        # confirmed STAY-ON-SQLITE for SHINRAI's air-gapped per-ns profile). busy_timeout
        # makes a reader/WAL-checkpoint contend-then-wait instead of raising SQLITE_BUSY —
        # matches the Core BE (shinraiDb.ts). Read-dominant RAG load covers the per-ns write mix.
        self._conn.execute("PRAGMA busy_timeout = 5000")
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.executescript(_MEM_SCHEMA)
            if graph_enabled():
                self._conn.executescript(_GRAPH_SCHEMA)
            self._verify_engraving()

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
        metadata: dict[str, str] | None = None,
    ) -> int:
        """Transactional idempotent re-index: the old document's rows (and
        their FTS entries) vanish and the new set lands, or nothing changes.
        ``embeddings`` row-aligns with ``rows`` (None = index without vectors
        is NOT allowed — the caller 503s honestly before reaching here)."""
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
                "INSERT OR REPLACE INTO documents (document_id, title, source_kind, chunk_count, indexed_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (document_id, title, source_kind, len(rows), _now()),
            )
            if metadata:
                self._conn.executemany(
                    "INSERT INTO document_metadata (document_id, key, value) VALUES (?, ?, ?)",
                    [(document_id, key, value) for key, value in sorted(metadata.items())],
                )
            for i, r in enumerate(rows):
                emb_blob = np.ascontiguousarray(embeddings[i], dtype=np.float32).tobytes()
                cur = self._conn.execute(
                    "INSERT INTO chunks (chunk_id, document_id, chunk_index, evidence_type,"
                    " table_index, content, wakati, char_start, char_end, page_start, page_end,"
                    " bbox, emb) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                        emb_blob,
                    ),
                )
                self._conn.execute(
                    "INSERT INTO chunks_fts (rowid, wakati) VALUES (?, ?)",
                    (cur.lastrowid, wakati_texts[i]),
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
        cur = self._conn.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
        return cur.rowcount

    def delete_document(self, document_id: str) -> int:
        with self._lock, self._conn:
            return self._delete_doc_rows(document_id)

    # ── retrieval primitives ─────────────────────────────────────────────────
    def document_ids_for_metadata(self, metadata: dict[str, str]) -> list[str]:
        if not metadata:
            return []
        terms = list(sorted(metadata.items()))
        predicates = " OR ".join("(key = ? AND value = ?)" for _ in terms)
        parameters: list[object] = [item for pair in terms for item in pair]
        parameters.append(len(terms))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT document_id FROM document_metadata WHERE {predicates} GROUP BY document_id HAVING COUNT(DISTINCT key) = ?",
                parameters,
            ).fetchall()
        return [str(row[0]) for row in rows]

    def bm25_top(
        self, match_expr: str, limit: int, document_id: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[tuple[int, float]]:
        """(rowid, bm25_rank) best-first. bm25() is lower-is-better; we return
        it as-is — RRF consumes RANKS, never raw scores."""
        if not match_expr:
            return []
        if document_ids is not None and not document_ids:
            return []
        if document_id is None and document_ids is None:
            sql = (
                "SELECT f.rowid, bm25(chunks_fts) AS r FROM chunks_fts f"
                " WHERE chunks_fts MATCH ? ORDER BY r LIMIT ?"
            )
            params: tuple = (match_expr, limit)
        elif document_id is not None:
            sql = (
                "SELECT f.rowid, bm25(chunks_fts) AS r FROM chunks_fts f"
                " JOIN chunks c ON c.id = f.rowid"
                " WHERE chunks_fts MATCH ? AND c.document_id = ? ORDER BY r LIMIT ?"
            )
            params = (match_expr, document_id, limit)
        else:
            qmarks = ",".join("?" for _ in document_ids or [])
            sql = (
                "SELECT f.rowid, bm25(chunks_fts) AS r FROM chunks_fts f"
                " JOIN chunks c ON c.id = f.rowid"
                f" WHERE chunks_fts MATCH ? AND c.document_id IN ({qmarks}) ORDER BY r LIMIT ?"
            )
            params = (match_expr, *(document_ids or []), limit)
        with self._lock:
            return [(int(a), float(b)) for a, b in self._conn.execute(sql, params).fetchall()]

    def dense_top(
        self, query_vec: np.ndarray, limit: int, document_id: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[tuple[int, float]]:
        """(rowid, cosine) best-first via brute-force dot (vectors stored
        L2-normalized; the query vec is normalized by the caller)."""
        if document_ids is not None and not document_ids:
            return []
        if document_id is None and document_ids is None:
            sql = "SELECT id, emb FROM chunks WHERE emb IS NOT NULL"
            params: tuple = ()
        elif document_id is not None:
            sql = "SELECT id, emb FROM chunks WHERE emb IS NOT NULL AND document_id = ?"
            params = (document_id,)
        else:
            qmarks = ",".join("?" for _ in document_ids or [])
            sql = f"SELECT id, emb FROM chunks WHERE emb IS NOT NULL AND document_id IN ({qmarks})"
            params = tuple(document_ids or [])
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        if not rows:
            return []
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        sims = mat @ query_vec.astype(np.float32)
        order = np.argsort(-sims)[:limit]
        return [(int(ids[i]), float(sims[i])) for i in order]

    def fetch_chunks(self, rowids: list[int]) -> dict[int, ChunkRow]:
        if not rowids:
            return {}
        qmarks = ",".join("?" for _ in rowids)
        with self._lock:
            rows = self._conn.execute(
                f"""SELECT c.id, c.chunk_id, c.document_id, d.title, c.chunk_index,
                           c.evidence_type, c.table_index, c.content, c.char_start,
                           c.char_end, c.page_start, c.page_end, c.bbox
                    FROM chunks c JOIN documents d ON d.document_id = c.document_id
                    WHERE c.id IN ({qmarks})""",
                rowids,
            ).fetchall()
        out: dict[int, ChunkRow] = {}
        for r in rows:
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
            )
        return out

    def chunks_for_document(self, document_id: str) -> list[str]:
        """The extracted-text spine for one document — every chunk's ``content``
        ordered by ``char_start`` (the source reading order). Used by the
        extracted-text path so non-rendered docs (docx/xlsx/office) preview as
        the text GBrain already holds, instead of showing blank. ns-confined by
        construction: there is no other tenant's data in this file."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT content FROM chunks WHERE document_id = ?"
                " ORDER BY char_start, chunk_index",
                (document_id,),
            ).fetchall()
        return [r[0] for r in rows]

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
            rows = self._conn.execute(
                "SELECT id, emb FROM mem_facts WHERE emb IS NOT NULL AND invalidated_at IS NULL"
            ).fetchall()
        if not rows:
            return []
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        sims = mat @ query_vec.astype(np.float32)
        order = np.argsort(-sims)[:limit]
        return [(int(ids[i]), float(sims[i])) for i in order]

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
