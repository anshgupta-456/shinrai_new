"""GBrain v1 service (FastAPI :8210) — GBRAIN-PLAN §2.

Degraded-mode retrieval, first-class: Sudachi-FTS5 BM25 + bge-m3 dense →
RRF(k=60, 0.7/0.3) → bge-reranker top_k. Zero LLM calls. The graph layer is
DDL-only behind SHINRAI_GBRAIN_GRAPH=1 (founder decision #3 — off until the
golden extraction eval passes).

The brain trusts NOTHING it is handed: ns guards fail closed (defense-in-
depth — Node owns the namespace), content/limits are clamped, and backend
failures degrade HONESTLY (flags in the response, never silently).
"""
from __future__ import annotations

import logging
import os

import numpy as np
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from shinrai_gbrain import __version__
from shinrai_gbrain.backends import EmbedClient, EmbedUnavailable, RerankClient
from shinrai_gbrain.embedding_registry import registry_payload
from shinrai_gbrain.fusion import rrf_fuse
from shinrai_gbrain.guards import (
    MAX_CHUNK_CHARS,
    MAX_CHUNKS_PER_DOC,
    MAX_TABLES_PER_DOC,
    GuardRejection,
    clamp_title,
    clamp_top_k,
    require_doc_id,
    require_facts,
    require_ns,
    require_query,
)
from shinrai_gbrain.nsstore import (
    ChunkRow,
    NsIntegrityError,
    NsStore,
    SectionRow,
    graph_enabled,
)
from shinrai_gbrain.tokenize_ja import fts_match_query, wakati_text

logger = logging.getLogger("shinrai-gbrain")

def _pool_env(name: str, default: int, lo: int, hi: int) -> int:
    """Bounded int from env; a malformed value falls back to the default rather
    than failing a search — pool SIZE is a tuning knob, never a correctness gate."""
    try:
        v = int(os.environ.get(name, "").strip())
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


CANDIDATE_POOL = _pool_env("SHINRAI_GBRAIN_CANDIDATE_POOL", 40, 5, 500)  # per lane (dense / bm25)
# Fused candidates handed to the reranker.
#
# ⚠ SIZING IS THROTTLE-COUPLED ON SPARK (2026-08-13). Spark prices admission with
# ``prefill_cost(n) = n + n²/1000`` against a 65536-unit per-tenant bucket — a
# QUADRATIC curve, deliberately so a 200k prompt costs more than a hundred 2k
# prompts. That is right for a generative prefill, but a reranker never prefills
# its batch as one sequence: it scores N independent query/passage pairs. Billing
# a 50-passage batch as one ~11.8k-token prompt costs 151,040 against a 65,536
# bucket — ~13x its real linear cost — so EVERY rerank call was rejected with
# ``tenant_throttled`` and GBrain silently degraded to RRF order.
#
# Measured curve at ~236 tokens/passage:  25→40,710 ok · 30→57,206 ok ·
# 40→98,553 THROTTLED · 50→151,040 THROTTLED. Ceiling ≈ 7,610 prompt tokens.
#
# The real upstream fix is to price rerank linearly (it is not one attention
# prefill); until that lands, keep the batch inside the curve. Default 50 is
# preserved for non-Spark backends — Spark deployments set the env.
RERANK_POOL = _pool_env("SHINRAI_GBRAIN_RERANK_POOL", 50, 5, 200)
MAX_DOCUMENT_TEXT_CHARS = 200000  # /document/text cap (extracted-text preview path)

# Document-identity header (retrieval signal, NEVER displayed). Chunks from
# near-identical documents (e.g. 100 quarterly financial reports) embed to
# near-identical vectors, so a generic query cannot select the right document
# and relevant chunks miss top-k (the measured 69.7% "no relevant chunk"
# failure). Prepending the document title + heading trail to the text we EMBED
# and BM25-index restores per-document distinctiveness. The stored/returned/
# cited ``content`` is untouched — the header is a retrieval signal only, never
# shown or cited (TRUST law: geometry/text ownership unchanged). Toggle off
# (SHINRAI_GBRAIN_IDENTITY_HEADER=0) for A/B or rollback → identical to the
# pre-change behavior. Any change to the identity text re-indexes a document at
# its next ingest; mixed header/no-header vectors stay comparable (same bge-m3).
IDENTITY_HEADER_ENABLED = os.environ.get("SHINRAI_GBRAIN_IDENTITY_HEADER", "1") != "0"
_IDENTITY_HEADER_MAX = 200  # chars — keep the header from diluting the chunk body


def _index_text(title: str, row: ChunkRow) -> str:
    """The text actually embedded + BM25-indexed for one chunk: a compact
    ``title ▸ section trail`` header + the chunk content. Retrieval signal ONLY —
    ``row.content`` (stored, returned, cited) is never modified. Disabled, or with
    no title/section available, returns the bare content (pre-change behavior)."""
    if not IDENTITY_HEADER_ENABLED:
        return row.content
    parts = [p for p in (title, row.section_path) if p]
    if not parts:
        return row.content
    header = " ▸ ".join(parts)[:_IDENTITY_HEADER_MAX]
    return f"{header}\n{row.content}"


def _chunk_rows_from_payload(
    document_id: str, chunks: object, tables: object
) -> list[ChunkRow]:
    """Map the /ingest contract → ChunkRow list. Malformed entries → 422
    (the producer is OUR ingest sidecar; garbage means something is wrong —
    fail closed, never index a guess)."""
    rows: list[ChunkRow] = []
    if not isinstance(chunks, list) or len(chunks) > MAX_CHUNKS_PER_DOC:
        raise GuardRejection(422, "chunks must be a list (bounded)", "chunks はリスト（上限あり）です")
    for c in chunks:
        if not isinstance(c, dict):
            raise GuardRejection(422, "chunk entries must be objects", "chunks の要素が不正です")
        idx = c.get("index")
        content = c.get("content")
        if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0:
            raise GuardRejection(422, "chunk.index must be a non-negative int", "chunk.index が不正です")
        if not isinstance(content, str) or not content.strip():
            raise GuardRejection(422, "chunk.content must be non-empty", "chunk.content が不正です")

        def _i(key: str, default: int) -> int:
            v = c.get(key, default)
            return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else default

        # ADDITIVE (P9): chunks may carry the same page_number/bbox anchors the
        # tables lane has always honored — the citation-rectangle primitive.
        page_number = c.get("page_number")
        has_pn = isinstance(page_number, int) and not isinstance(page_number, bool) and page_number >= 1
        c_bbox = c.get("bbox")
        c_bbox_ok = (
            isinstance(c_bbox, list)
            and len(c_bbox) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in c_bbox)
        )
        # ADDITIVE (Stage 4): the deterministic heading section this chunk sits
        # in (document-first RAG). Absent → None → pre-Stage-4 behavior.
        sec_id = c.get("section_id")
        sec_id = sec_id if isinstance(sec_id, str) and sec_id.strip() and len(sec_id) <= 256 else None
        sec_path = c.get("section_path")
        sec_path = sec_path[:2048] if isinstance(sec_path, str) and sec_path else None
        rows.append(
            ChunkRow(
                chunk_id=f"{document_id}:chunk:{idx}",
                document_id=document_id,
                title="",
                chunk_index=idx,
                evidence_type="chunk",
                table_index=None,
                content=content[:MAX_CHUNK_CHARS],
                char_start=_i("char_start", 0),
                char_end=_i("char_end", 0),
                page_start=page_number if has_pn else _i("page_start", 1),
                page_end=page_number if has_pn else _i("page_end", 1),
                bbox=[float(v) for v in c_bbox] if c_bbox_ok else None,
                section_id=sec_id,
                section_path=sec_path,
            )
        )
    if tables is None:
        tables = []
    if not isinstance(tables, list) or len(tables) > MAX_TABLES_PER_DOC:
        raise GuardRejection(422, "tables must be a list (bounded)", "tables はリスト（上限あり）です")
    for t in tables:
        if not isinstance(t, dict):
            continue  # tables lane is fail-soft end-to-end (ingest doctrine)
        ti = t.get("table_index")
        if not isinstance(ti, int) or isinstance(ti, bool) or ti < 0:
            continue
        content = t.get("markdown") or t.get("raw_text") or ""
        if not isinstance(content, str) or not content.strip():
            continue
        page = t.get("page_number")
        page = page if isinstance(page, int) and not isinstance(page, bool) and page >= 1 else 1
        bbox = t.get("bbox")
        bbox_ok = (
            isinstance(bbox, list)
            and len(bbox) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bbox)
        )
        rows.append(
            ChunkRow(
                chunk_id=f"{document_id}:table:{ti}",
                document_id=document_id,
                title="",
                chunk_index=len(rows),
                evidence_type="table",
                table_index=ti,
                content=content[:MAX_CHUNK_CHARS],
                char_start=0,
                char_end=0,
                page_start=page,
                page_end=page,
                bbox=[float(v) for v in bbox] if bbox_ok else None,
            )
        )
    if not rows:
        raise GuardRejection(422, "nothing to index", "インデックス対象がありません")
    return rows


def _section_rows_from_payload(document_id: str, sections: object) -> list[SectionRow]:
    """Map the ADDITIVE /index ``sections[]`` (the ingest heading tree) →
    SectionRow. FAIL-SOFT by design: absent / not-a-list / malformed entries are
    skipped, never a 422 — a producer that sends no sections (a pre-Stage-4 BE)
    must still index normally. Values are clamped like the chunk lane."""
    if not isinstance(sections, list):
        return []
    out: list[SectionRow] = []
    for s in sections[:MAX_CHUNKS_PER_DOC]:
        if not isinstance(s, dict):
            continue
        sid = s.get("section_id")
        if not isinstance(sid, str) or not sid.strip() or len(sid) > 256:
            continue

        def _int(key: str, default):
            v = s.get(key, default)
            return v if isinstance(v, int) and not isinstance(v, bool) else default

        parent = s.get("parent_id")
        parent = parent if isinstance(parent, str) and parent.strip() and len(parent) <= 256 else None
        heading = s.get("heading")
        heading = heading[:1024] if isinstance(heading, str) else ""
        path = s.get("section_path")
        path = path[:2048] if isinstance(path, str) else ""
        ps = _int("page_start", None)
        pe = _int("page_end", None)
        out.append(
            SectionRow(
                section_id=sid,
                parent_id=parent,
                level=_int("level", 1),
                heading=heading,
                section_path=path,
                char_start=_int("char_start", 0),
                char_end=_int("char_end", 0),
                page_start=ps,
                page_end=pe,
            )
        )
    return out


# ── Stage 5: section-aware retrieval helpers (all deterministic, no LLM) ──────
MAX_SECTION_EXPANSION_CHARS = 8000  # parent-expansion text cap per section


def _require_section_scope(section_id: object, doc_filter: str | None) -> str | None:
    """Opt-in section scope. Section ids are document-local, so scoping needs a
    ``document_id``; a bare section_id is a 422 (fail-closed, not a silent
    whole-corpus search)."""
    if section_id is None:
        return None
    if not isinstance(section_id, str) or not section_id.strip() or len(section_id) > 256:
        raise GuardRejection(422, "section_id is invalid", "section_id が不正です")
    if doc_filter is None:
        raise GuardRejection(
            422, "section_id requires document_id", "section_id には document_id が必要です"
        )
    return section_id


def _optional_min_score(v: object) -> float | None:
    """Configurable evidence threshold; absent → no threshold (unchanged)."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise GuardRejection(422, "min_score must be a number", "min_score は数値です")
    return float(v)


def _dedup_candidates(
    ordered: list[tuple[int, float]], chunks: dict
) -> list[tuple[int, float]]:
    """Duplicate suppression: keep the highest-ranked of each set of chunks with
    identical normalized content. Deterministic, order-preserving, conservative
    (exact whitespace-normalized match only — never suppresses distinct prose,
    so overlap chunks, which differ, are all retained)."""
    kept: list[tuple[int, float]] = []
    seen: set[str] = set()
    for rid, score in ordered:
        norm = " ".join(chunks[rid].content.split())
        if norm in seen:
            continue
        seen.add(norm)
        kept.append((rid, score))
    return kept


def _section_expansion(store, results: list[dict]) -> list[dict]:
    """Parent expansion: for each DISTINCT (document_id, section_id) among the
    hits, the reconstructed section text (its prose chunks + subsections, nested
    span), bounded. Additive — the per-hit results and their citations are
    untouched; this only gives the grounding layer the surrounding section."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for r in results:
        sid = r.get("section_id")
        did = r.get("document_id")
        if not sid or not did or (did, sid) in seen:
            continue
        seen.add((did, sid))
        sec = store.fetch_section(did, sid)
        if sec is None:
            continue
        text = "\n\n".join(store.chunks_in_range(did, sec.char_start, sec.char_end))
        out.append(
            {
                "document_id": did,
                "section_id": sid,
                "section_path": sec.section_path,
                "heading": sec.heading,
                "page_start": sec.page_start,
                "page_end": sec.page_end,
                "content": text[:MAX_SECTION_EXPANSION_CHARS],
                "truncated": len(text) > MAX_SECTION_EXPANSION_CHARS,
            }
        )
    return out


def build_app(
    embed: EmbedClient | None = None,
    rerank: RerankClient | None = None,
    data_dir: str | None = None,
) -> FastAPI:
    """Backends injected (tests); production wiring from env."""
    embed = embed if embed is not None else EmbedClient()
    rerank = rerank if rerank is not None else RerankClient()

    app = FastAPI(title="shinrai-gbrain", version=__version__)

    @app.exception_handler(GuardRejection)
    async def guard_handler(request: Request, exc: GuardRejection):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"en": exc.detail_en, "ja": exc.detail_ja}},
        )

    @app.exception_handler(NsIntegrityError)
    async def integrity_handler(request: Request, exc: NsIntegrityError):
        # fail-closed: never serve from a file whose engraving disagrees
        return JSONResponse(status_code=500, content={"error": {"en": str(exc), "ja": "名前空間の整合性エラー"}})

    async def _json_body(request: Request) -> dict:
        try:
            body = await request.json()
        except Exception:
            raise GuardRejection(422, "body must be JSON", "JSON ボディが必要です") from None
        if not isinstance(body, dict):
            raise GuardRejection(422, "body must be a JSON object", "JSON オブジェクトが必要です")
        return body

    @app.get("/health")
    async def health():
        return {
            "ok": True,
            "service": "shinrai-gbrain",
            "version": __version__,
            "graph_enabled": graph_enabled(),
            "embed_configured": embed.configured,
            "rerank_configured": rerank.configured,
            "embedding_registry": registry_payload(),
        }

    @app.get("/embedding/registry")
    async def embedding_registry():
        return registry_payload()

    @app.post("/index")
    async def index(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        document_id = require_doc_id(body.get("document_id"))
        title = clamp_title(body.get("title"))
        source_kind = body.get("source_kind")
        source_kind = source_kind if isinstance(source_kind, str) and len(source_kind) <= 64 else "text"
        rows = _chunk_rows_from_payload(document_id, body.get("chunks"), body.get("tables"))
        sections = _section_rows_from_payload(document_id, body.get("sections"))

        def work() -> dict:
            # The embed + BM25 input carries a document-identity header (title +
            # section trail); the STORED content stays clean. Both lanes use the
            # SAME augmented text so dense and lexical retrieval agree on identity.
            index_texts = [_index_text(title, r) for r in rows]
            # Embed FIRST (slow, networked) — only a fully-embedded set ever
            # touches the store (no half-indexed documents, GBRAIN-PLAN §0).
            try:
                embs = embed.embed(index_texts)
            except EmbedUnavailable as exc:
                logger.warning("index honest-fail (embed down): %s", exc)
                raise GuardRejection(
                    503,
                    "embedding backend unavailable — document not indexed",
                    "埋め込みバックエンドが利用できないため、インデックスしていません",
                ) from exc
            wakatis = [wakati_text(t) for t in index_texts]
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                n = store.replace_document(
                    document_id, title, source_kind, rows, embs, wakatis, sections
                )
            finally:
                store.close()
            return {
                "ok": True,
                "document_id": document_id,
                "chunks_indexed": n,
                "sections_indexed": len(sections),
            }

        result = await run_in_threadpool(work)
        logger.info(
            "index ok tenant=%s product=%s doc=%s chunks=%d",
            tenant_id, product, document_id, result["chunks_indexed"],
        )
        return result

    @app.post("/document/text")
    async def document_text(request: Request):
        """The extracted-text path for non-rendered docs (office formats etc.).

        Returns the concatenated chunk text GBrain already holds for one
        document so the FE can preview docx/xlsx/office files that render
        blank. ns-gated EXACTLY like /index (defense-in-depth, fail-closed)."""
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        document_id = require_doc_id(body.get("document_id"))

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                contents = store.chunks_for_document(document_id)
            finally:
                store.close()
            if not contents:
                return {"ok": True, "document_id": document_id, "text": "", "char_count": 0, "truncated": False}
            text = "\n\n".join(contents)
            truncated = len(text) > MAX_DOCUMENT_TEXT_CHARS
            if truncated:
                text = text[:MAX_DOCUMENT_TEXT_CHARS]
            return {
                "ok": True,
                "document_id": document_id,
                "text": text,
                "char_count": len(text),
                "truncated": truncated,
            }

        return await run_in_threadpool(work)

    @app.post("/search")
    async def search(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        query = require_query(body.get("query"))
        top_k = clamp_top_k(body.get("top_k"))
        doc_filter = body.get("document_id")
        doc_filter = require_doc_id(doc_filter) if doc_filter is not None else None
        # Stage 5 knobs — all opt-in; absent → pre-Stage-5 behavior exactly.
        section_scope = _require_section_scope(body.get("section_id"), doc_filter)
        min_score = _optional_min_score(body.get("min_score"))
        expand_parents = body.get("expand_parents") is True
        suppress_dupes = body.get("suppress_duplicates") is not False  # default ON

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                # Section scope → the section's NESTED char span (covers its
                # subsections). An unknown section resolves to an empty range
                # (1,0) that matches nothing — honest, not a silent whole-doc
                # search.
                char_range: tuple[int, int] | None = None
                if section_scope is not None:
                    sec = store.fetch_section(doc_filter, section_scope)
                    char_range = (sec.char_start, sec.char_end) if sec is not None else (1, 0)

                dense_used = True
                dense_ids: list[int] = []
                try:
                    qmat = embed.embed([query])
                    qvec = qmat[0]
                    dense_ids = [
                        rid for rid, _ in store.dense_top(qvec, CANDIDATE_POOL, doc_filter, char_range)
                    ]
                except EmbedUnavailable as exc:
                    dense_used = False
                    logger.warning("search degrade: dense lane skipped (embed down): %s", exc)
                bm25_ids = [
                    rid
                    for rid, _ in store.bm25_top(
                        fts_match_query(query), CANDIDATE_POOL, doc_filter, char_range
                    )
                ]
                fused = rrf_fuse(dense_ids, bm25_ids, RERANK_POOL)
                chunks = store.fetch_chunks([rid for rid, _ in fused])

                ordered = [(rid, score) for rid, score in fused if rid in chunks]
                # Duplicate suppression BEFORE rerank so the reranker never
                # spends its budget on repeats.
                if suppress_dupes:
                    ordered = _dedup_candidates(ordered, chunks)

                rerank_used = False
                final: list[tuple[int, float]] = ordered[:top_k]
                if ordered:
                    rr = rerank.rerank(query, [chunks[rid].content for rid, _ in ordered], top_k)
                    if rr is not None:
                        final = [(ordered[i][0], score) for i, score in rr]
                        rerank_used = True

                # Configurable evidence threshold → drives honest abstention.
                if min_score is not None:
                    final = [(rid, score) for rid, score in final if score >= min_score]

                results = []
                for rid, score in final:
                    c = chunks[rid]
                    results.append(
                        {
                            "chunk_id": c.chunk_id,
                            "document_id": c.document_id,
                            "title": c.title,
                            "chunk_index": c.chunk_index,
                            "content": c.content,
                            "char_start": c.char_start,
                            "char_end": c.char_end,
                            "page_start": c.page_start,
                            "page_end": c.page_end,
                            "evidence_type": c.evidence_type,
                            "table_index": c.table_index,
                            "bbox": c.bbox,
                            # ADDITIVE (Stage 4): the chunk's heading section — the
                            # deterministic scoping trail for grounding + citations.
                            "section_id": c.section_id,
                            "section_path": c.section_path,
                            "source_kind": c.source_kind,
                            "score": score,
                        }
                    )

                # evidence_types filter (additive for memory v2 + team facts).
                # If caller passes evidence_types: ["memory"] we return only those.
                # Default (no filter or normal RAG): exclude "memory" so facts never pollute doc search or the Brain console.
                requested = body.get("evidence_types")
                if isinstance(requested, list) and requested:
                    allowed = set(str(x) for x in requested)
                    results = [r for r in results if r.get("evidence_type") in allowed]
                else:
                    results = [r for r in results if r.get("evidence_type") != "memory"]

                resp = {
                    "results": results,
                    "dense_used": dense_used,
                    "rerank_used": rerank_used,
                    # Honest abstention: zero surviving evidence (no match, or all
                    # below min_score) → the grounding layer should decline, not guess.
                    "abstained": len(results) == 0,
                }
                if expand_parents:
                    resp["sections"] = _section_expansion(store, results)
                return resp
            finally:
                store.close()

        return await run_in_threadpool(work)

    # ── memory v2 (M-A): the per-(tenant×product) semantic-memory lane ────────
    @app.post("/memory/remember")
    async def memory_remember(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        facts = require_facts(body.get("facts"))

        def work() -> dict:
            try:
                embs = embed.embed([f["content"] for f in facts])
            except EmbedUnavailable as exc:
                logger.warning("remember honest-fail (embed down): %s", exc)
                raise GuardRejection(
                    503,
                    "embedding backend unavailable — facts not stored",
                    "埋め込みバックエンドが利用できないため、記憶を保存していません",
                ) from exc
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                outcomes: dict[str, int] = {}
                for i, f in enumerate(facts):
                    res = store.remember_fact(
                        f["fact_id"], f["content"], wakati_text(f["content"]),
                        f["source_ref"], embs[i],
                    )
                    outcomes[res] = outcomes.get(res, 0) + 1
                stats = store.mem_stats()
            finally:
                store.close()
            return {"ok": True, "stored": len(facts), "outcomes": outcomes, **stats}

        result = await run_in_threadpool(work)
        logger.info(
            "memory remember tenant=%s product=%s stored=%d facts_total=%d",
            tenant_id, product, result["stored"], result["facts"],
        )
        return result

    @app.post("/memory/recall")
    async def memory_recall(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        query = require_query(body.get("query"))
        top_k = clamp_top_k(body.get("top_k"))

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                dense_used = True
                dense_ids: list[int] = []
                try:
                    qvec = embed.embed([query])[0]
                    dense_ids = [rid for rid, _ in store.mem_dense_top(qvec, CANDIDATE_POOL)]
                except EmbedUnavailable as exc:
                    dense_used = False
                    logger.warning("recall degrade: dense lane skipped (embed down): %s", exc)
                bm25_ids = [rid for rid, _ in store.mem_bm25_top(fts_match_query(query), CANDIDATE_POOL)]
                fused = rrf_fuse(dense_ids, bm25_ids, RERANK_POOL)
                facts = store.mem_fetch([rid for rid, _ in fused])

                ordered = [(rid, score) for rid, score in fused if rid in facts]
                rerank_used = False
                final = ordered[:top_k]
                if ordered:
                    rr = rerank.rerank(query, [facts[rid].content for rid, _ in ordered], top_k)
                    if rr is not None:
                        final = [(ordered[i][0], score) for i, score in rr]
                        rerank_used = True

                results = []
                for rid, score in final:
                    m = facts[rid]
                    results.append({
                        "fact_id": m.fact_id,
                        "content": m.content,
                        "source_ref": m.source_ref,
                        "first_seen": m.first_seen,
                        "last_seen": m.last_seen,
                        "score": score,
                    })
                store.touch_facts([r["fact_id"] for r in results])
            finally:
                store.close()
            return {"results": results, "dense_used": dense_used, "rerank_used": rerank_used}

        return await run_in_threadpool(work)

    @app.post("/memory/list")
    async def memory_list(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        # The panel lists facts (NOT a top_k retrieval) — allow 1..200, default 50.
        # NB: do NOT use clamp_top_k here (it caps at 50 and would 422 a larger
        # list request — the bug the live panel surfaced: BE sent limit=100).
        raw = body.get("limit")
        if raw is None:
            limit = 50
        elif isinstance(raw, bool) or not isinstance(raw, int) or raw < 1 or raw > 200:
            raise GuardRejection(422, "limit must be an integer 1..200", "limit は 1〜200 の整数です")
        else:
            limit = raw

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                facts = store.list_facts(limit)
            finally:
                store.close()
            return {"facts": [
                {
                    "fact_id": m.fact_id, "content": m.content, "source_ref": m.source_ref,
                    "first_seen": m.first_seen, "last_seen": m.last_seen, "last_used": m.last_used,
                }
                for m in facts
            ]}

        return await run_in_threadpool(work)

    @app.post("/memory/forget")
    async def memory_forget(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        fact_id = body.get("fact_id")
        if not isinstance(fact_id, str) or not fact_id.strip() or len(fact_id) > 256:
            raise GuardRejection(422, "fact_id is required", "fact_id は必須です")

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                forgotten = store.forget_fact(fact_id)
            finally:
                store.close()
            return {"ok": True, "forgotten": forgotten}

        return await run_in_threadpool(work)

    @app.post("/documents/delete")
    async def documents_delete(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        document_id = require_doc_id(body.get("document_id"))

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                removed = store.delete_document(document_id)
            finally:
                store.close()
            return {"ok": True, "removed": removed}

        return await run_in_threadpool(work)

    return app


app = build_app()
