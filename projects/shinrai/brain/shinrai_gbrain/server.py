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

import json
import logging
import os
import re
import time

import numpy as np
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from shinrai_gbrain import __version__
from shinrai_gbrain.backends import (
    EmbedClient,
    EmbedUnavailable,
    RerankClient,
    search_embed_timeout_s,
    search_rerank_timeout_s,
)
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
    MAX_SEARCH_DOC_IDS,
    ChunkRow,
    NsIntegrityError,
    NsStore,
    SectionRow,
    graph_enabled,
)
from shinrai_gbrain.query_meta import apply_meta_scores, doc_first_enabled, doc_first_n, select_top_documents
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
# At most this many chunks from one document in a /search result (audit B4 /
# Stage 6.3). 0 disables the cap. Default 3 so near-identical quarterly reports
# cannot consume every top_k slot.
PER_DOC_CAP = _pool_env("SHINRAI_GBRAIN_PER_DOC_CAP", 3, 0, 50)
_NEAR_DUP_JACCARD = 0.85
MAX_DOCUMENT_TEXT_CHARS = 200000  # /document/text cap (extracted-text preview path)
_VISION_PLACEHOLDER = re.compile(r"\[Non-Text\]", re.IGNORECASE)


def _clean_extracted_text(text: str) -> str:
    """Drop vision-lane figure placeholders from the Files extracted preview."""
    text = _VISION_PLACEHOLDER.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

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
_IDENTITY_JSON_MAX = 4000
_IDENTITY_STR_KEYS = ("doc_type", "issuer", "title_text", "lang", "source")
_IDENTITY_FIELD_MAX = 200
_META_JSON_MAX = 4000
_META_ROW_LABEL_MAX = 500
_META_BLOCK_TYPES = frozenset(
    {"table", "table_row", "prose", "list", "kv", "heading", "caption", "boilerplate"}
)
_META_SOURCE_LANES = frozenset(
    {"deterministic", "pixelrag", "unlimited-ocr", "qwen9b", "asr", "ocr"}
)
_META_STR_LISTS = {
    "numbers": (32, 32),
    "dates": (16, 32),
    "currencies": (8, 16),
    "units": (16, 32),
    "entities": (16, 80),
}


def _period_label(ident: dict) -> str | None:
    period = ident.get("period")
    if not isinstance(period, dict):
        return None
    bits: list[str] = []
    fy = period.get("fy")
    if isinstance(fy, int) and not isinstance(fy, bool) and 1900 <= fy <= 2100:
        bits.append(f"FY{fy}")
        if ident.get("lang") == "ja":
            bits.append(f"{fy}年度")
    q = period.get("quarter")
    if isinstance(q, str) and q.strip():
        bits.append(q.strip()[:8])
    if bits:
        return " ".join(bits)
    date = period.get("date")
    if isinstance(date, str) and date.strip():
        return date.strip()[:32]
    return None


def _optional_identity(v: object) -> dict | None:
    """Fail-soft document identity card. Malformed → None (filename title remains)."""
    if not isinstance(v, dict):
        return None
    out: dict = {}
    for key in _IDENTITY_STR_KEYS:
        s = v.get(key)
        if isinstance(s, str) and s.strip():
            out[key] = s.strip()[:_IDENTITY_FIELD_MAX]
    period = v.get("period")
    if isinstance(period, dict):
        p: dict = {}
        fy = period.get("fy")
        if isinstance(fy, int) and not isinstance(fy, bool) and 1900 <= fy <= 2100:
            p["fy"] = fy
        q = period.get("quarter")
        if isinstance(q, str) and q.strip():
            p["quarter"] = q.strip()[:8]
        d = period.get("date")
        if isinstance(d, str) and d.strip():
            p["date"] = d.strip()[:32]
        if p:
            out["period"] = p
    conf = v.get("confidence")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool):
        out["confidence"] = max(0.0, min(1.0, float(conf)))
    dumped = json.dumps(out, ensure_ascii=False) if out else ""
    if not dumped or len(dumped) > _IDENTITY_JSON_MAX:
        return None
    return out or None


_QUALITY_JSON_MAX = 8000
_QUALITY_WARN_MAX = 16
_QUALITY_PAGE_CAP = 64
_QUALITY_WARN_LEN = 80


def _optional_int_list(v: object, cap: int = _QUALITY_PAGE_CAP) -> list[int]:
    if not isinstance(v, list):
        return []
    out: list[int] = []
    for x in v[:cap]:
        if isinstance(x, int) and not isinstance(x, bool) and x >= 0:
            out.append(x)
    return out


def _optional_quality(v: object) -> dict | None:
    """Fail-soft document quality card. Malformed → None (index still proceeds)."""
    if not isinstance(v, dict):
        return None
    out: dict = {}
    if "ocr_used" in v:
        out["ocr_used"] = v["ocr_used"] is True
    for key in ("tables_detected", "tables_with_structure"):
        n = v.get(key)
        if isinstance(n, int) and not isinstance(n, bool) and n >= 0:
            out[key] = min(n, 10_000)
    for key in ("mean_confidence", "reading_order_confidence"):
        n = v.get(key)
        if isinstance(n, (int, float)) and not isinstance(n, bool):
            out[key] = max(0.0, min(1.0, float(n)))
    pages = _optional_int_list(v.get("low_confidence_pages"))
    if pages:
        out["low_confidence_pages"] = pages
    empty = _optional_int_list(v.get("empty_pages"))
    if empty:
        out["empty_pages"] = empty
    warns = v.get("warnings")
    if isinstance(warns, list):
        cleaned = [
            s.strip()[:_QUALITY_WARN_LEN]
            for s in warns[:_QUALITY_WARN_MAX]
            if isinstance(s, str) and s.strip()
        ]
        if cleaned:
            out["warnings"] = cleaned
    dumped = json.dumps(out, ensure_ascii=False) if out else ""
    if not dumped or len(dumped) > _QUALITY_JSON_MAX:
        return None
    return out or None


def _optional_meta(v: object) -> dict | None:
    """Fail-soft chunk meta. Known keys only; malformed / oversized → None."""
    if not isinstance(v, dict):
        return None
    out: dict = {}
    bt = v.get("block_type")
    if isinstance(bt, str) and bt in _META_BLOCK_TYPES:
        out["block_type"] = bt
    rl = v.get("row_label")
    if isinstance(rl, str) and rl.strip():
        out["row_label"] = rl.strip()[:_META_ROW_LABEL_MAX]
    for key, (max_n, max_len) in _META_STR_LISTS.items():
        cleaned = _str_list(v.get(key), max_n, max_len)
        if cleaned:
            out[key] = cleaned
    tid = v.get("table_id")
    if isinstance(tid, int) and not isinstance(tid, bool) and tid >= 0:
        out["table_id"] = tid
    ri = v.get("row_index")
    if isinstance(ri, int) and not isinstance(ri, bool) and ri >= 0:
        out["row_index"] = ri
    hl = v.get("heading_local")
    if isinstance(hl, str) and hl.strip():
        out["heading_local"] = hl.strip()[:200]
    lang = v.get("lang")
    if lang in ("ja", "en"):
        out["lang"] = lang
    lane = v.get("source_lane")
    if isinstance(lane, str) and lane in _META_SOURCE_LANES:
        out["source_lane"] = lane
    pr = v.get("position_ratio")
    if isinstance(pr, (int, float)) and not isinstance(pr, bool) and 0.0 <= float(pr) <= 1.0:
        out["position_ratio"] = round(float(pr), 4)
    ct = v.get("chunks_total")
    if isinstance(ct, int) and not isinstance(ct, bool) and ct >= 1:
        out["chunks_total"] = ct
    dens = v.get("char_density")
    if isinstance(dens, int) and not isinstance(dens, bool) and dens >= 0:
        out["char_density"] = dens
    conf = v.get("ocr_confidence")
    if isinstance(conf, (int, float)) and not isinstance(conf, bool):
        out["ocr_confidence"] = max(0.0, min(1.0, float(conf)))
    dumped = json.dumps(out, ensure_ascii=False) if out else ""
    if not dumped or len(dumped) > _META_JSON_MAX:
        return None
    return out


def _str_list(v: object, max_n: int, max_len: int) -> list[str] | None:
    if not isinstance(v, list):
        return None
    out: list[str] = []
    for item in v[:max_n]:
        if isinstance(item, str) and item.strip() and len(item) <= max_len:
            out.append(item.strip())
    return out or None


_RETRIEVAL_PREFIX_MAX = 400


def _row_label_text(row: ChunkRow) -> str:
    meta = row.meta if isinstance(row.meta, dict) else None
    if not meta:
        return ""
    rl = meta.get("row_label")
    if isinstance(rl, str) and rl.strip():
        return rl.strip()[:_META_ROW_LABEL_MAX]
    return ""


def _retrieval_prefix_text(row: ChunkRow) -> str:
    raw = row.retrieval_prefix
    if not isinstance(raw, str):
        return ""
    collapsed = " ".join(raw.split())
    return collapsed[:_RETRIEVAL_PREFIX_MAX]


def _join_retrieval_layers(*parts: str) -> str:
    return "\n".join(p for p in parts if p)


def _header_parts(title: str, row: ChunkRow, identity: dict | None) -> list[str]:
    ident = identity if isinstance(identity, dict) else None
    parts: list[str] = []
    seen: set[str] = set()
    if ident:
        period = _period_label(ident)
        for raw in (ident.get("issuer"), ident.get("title_text"), period):
            if not isinstance(raw, str):
                continue
            p = raw.strip()
            if p and p not in seen:
                parts.append(p)
                seen.add(p)
    if not parts and title:
        parts.append(title)
        seen.add(title)
    if row.section_path and row.section_path not in seen:
        parts.append(row.section_path)
    return parts


def _compose_retrieval_text(title: str, row: ChunkRow, identity: dict | None = None) -> str:
    """Build the dense/BM25/rerank string. Never mutates ``row.content``.

    Table-row ``meta.row_label`` sits on its own line *below* the identity
    header so a 200-char header cap cannot truncate column names. Stage 3.4
    ``retrieval_prefix`` (LLM situating sentence) sits below the label and
    above the body — retrieval only, never cited.
    """
    body = row.content
    label = _row_label_text(row)
    prefix = _retrieval_prefix_text(row)
    if not IDENTITY_HEADER_ENABLED:
        return _join_retrieval_layers(label, prefix, body)
    parts = _header_parts(title, row, identity)
    if not parts:
        return _join_retrieval_layers(label, prefix, body)
    header = " ▸ ".join(parts)[:_IDENTITY_HEADER_MAX]
    return _join_retrieval_layers(header, label, prefix, body)


def _retrieval_text(title: str, row: ChunkRow, identity: dict | None = None) -> str:
    """The ONE text used by dense, BM25, AND rerank.

    Prefers the persisted ``retrieval_text`` column so every lane sees the same
    string. Compact identity-card + section header + optional 3.4 prefix +
    chunk body. Retrieval signal ONLY — ``row.content`` (stored, returned,
    cited) is never modified.
    """
    if isinstance(row.retrieval_text, str) and row.retrieval_text.strip():
        return row.retrieval_text
    ident = identity if isinstance(identity, dict) else row.identity
    return _compose_retrieval_text(title, row, ident if isinstance(ident, dict) else None)


def _index_text(title: str, row: ChunkRow, identity: dict | None = None) -> str:
    """Alias kept for tests and the /index embed+BM25 call sites."""
    return _retrieval_text(title, row, identity)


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
        primary = c.get("primary_content")
        primary = primary[:MAX_CHUNK_CHARS] if isinstance(primary, str) and primary.strip() else None
        raw_prefix = c.get("retrieval_prefix")
        prefix = None
        if isinstance(raw_prefix, str):
            collapsed = " ".join(raw_prefix.split())
            if collapsed:
                prefix = collapsed[:_RETRIEVAL_PREFIX_MAX]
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
                primary_content=primary,
                meta=_optional_meta(c.get("meta")),
                retrieval_prefix=prefix,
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
NEIGHBOUR_RADIUS = 2
MAX_NEIGHBOUR_ROWS = 8


def _require_doc_ids(raw: object, doc_filter: str | None) -> list[str] | None:
    """``document_ids`` on /search: absent → None (no restriction); else 1..MAX_SEARCH_DOC_IDS valid ids, deduplicated
    in order. Refused (422) when combined with ``document_id``, empty, too long or holding an invalid id: a list the
    store would trim (``_DOC_IDS_MAX``) must never reach it silently."""
    if raw is None:
        return None
    if doc_filter is not None:
        raise GuardRejection(422, "document_id and document_ids cannot be combined", "document_id と document_ids は同時に指定できません")
    if not isinstance(raw, list) or not raw or len(raw) > MAX_SEARCH_DOC_IDS:
        raise GuardRejection(
            422,
            f"document_ids must be a list of 1..{MAX_SEARCH_DOC_IDS} ids",
            f"document_ids は 1〜{MAX_SEARCH_DOC_IDS} 件のリストです",
        )
    return list(dict.fromkeys(require_doc_id(d) for d in raw))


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


# Stage 6.5: optional min_score floor. DEFAULT OFF — a 0.0 floor emptied
# retrieval when the query named an OCR-missed token (BECO / Camlin) even
# though the gold page ranked first at a negative logit.
# Opt-in: SHINRAI_GBRAIN_MIN_SCORE=0 (or another float). off/none/false/no
# and unset/bogus → no filter. Body min_score still wins when sent.
DEFAULT_MIN_SCORE = None
_MIN_SCORE_OFF = frozenset({"off", "none", "false", "no"})


def _optional_min_score(v: object) -> float | None:
    """Body min_score. Absent/null → None so the configured floor can apply."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise GuardRejection(422, "min_score must be a number", "min_score は数値です")
    return float(v)


def _configured_min_score() -> float | None:
    """Env floor used when the request omits min_score. None = no filter."""
    raw = os.environ.get("SHINRAI_GBRAIN_MIN_SCORE")
    if raw is None:
        return DEFAULT_MIN_SCORE
    s = raw.strip().lower()
    if s in _MIN_SCORE_OFF or s == "":
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _limited(client, timeout_s: float):
    """The backend with a search's shorter wait (backends.SEARCH_*); a test double without the knob is used as it is."""
    limit = getattr(client, "with_timeout", None)
    return limit(timeout_s) if callable(limit) else client


SLOW_SEARCH_LOG_ENV = "SHINRAI_GBRAIN_SLOW_SEARCH_LOG_S"


def _log_if_slow(what: str, started: float, embed_s: float, embed_ok: bool, rerank_s: float, rerank_ok: bool | None) -> None:
    """One line for a slow search, saying which step took the time — a busy box and a slow store look alike from outside."""
    try:
        threshold = float(os.environ.get(SLOW_SEARCH_LOG_ENV) or 5.0)
    except ValueError:
        threshold = 5.0
    total = time.monotonic() - started
    if total < threshold:
        return
    rerank = "not run" if rerank_ok is None else f"{rerank_s:.1f} s{'' if rerank_ok else ' (gave up)'}"
    logger.warning(
        "slow %s %.1f s: embed %.1f s%s, rerank %s, the rest %.1f s",
        what,
        total,
        embed_s,
        "" if embed_ok else " (gave up)",
        rerank,
        max(0.0, total - embed_s - rerank_s),
    )


def _token_jaccard(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _shingle_jaccard(a: str, b: str, n: int = 8) -> float:
    """Character n-gram Jaccard so JA (no spaces) still near-dup-matches."""
    na, nb = " ".join(a.split()), " ".join(b.split())
    if not na or not nb:
        return 0.0

    def grams(s: str) -> set[str]:
        if len(s) < n:
            return {s}
        return {s[i : i + n] for i in range(len(s) - n + 1)}

    ga, gb = grams(na), grams(nb)
    return len(ga & gb) / len(ga | gb)


def _own_text(chunk) -> str:
    """The text a chunk adds: what the grounding layer shows the model and cites.

    Chunker contract: ``content = previous_tail + '\\n\\n' + own_text`` and the char span covers ``own_text`` only. The
    clean span (``primary_content``) wins when stored; otherwise the overlap prefix is cut off the way the BE does it
    (brainClient.ts ownText), and anything that does not fit the contract is compared whole.
    """
    primary = (getattr(chunk, "primary_content", None) or "").strip()
    if primary:
        return primary
    content = chunk.content or ""
    span = (getattr(chunk, "char_end", 0) or 0) - (getattr(chunk, "char_start", 0) or 0)
    if 0 < span < len(content):
        cut = len(content) - span
        if cut >= 2 and content[cut - 2 : cut] == "\n\n":
            return content[cut:]
    return content


def _is_near_duplicate(kept: str, candidate: str) -> bool:
    return (
        _token_jaccard(kept, candidate) >= _NEAR_DUP_JACCARD
        or _shingle_jaccard(kept, candidate) >= _NEAR_DUP_JACCARD
    )


def _dedup_candidates(
    ordered: list[tuple[int, float]], chunks: dict
) -> list[tuple[int, float]]:
    """Keep the highest-ranked of exact and near-duplicate chunks *within one document*, judged on each chunk's OWN
    text. Identical OCR under two file_ids (re-ingest leftover) must both survive — otherwise the live id is hidden
    and hit@5 is a miss.

    A chunk that merely begins with its neighbour's tail is NOT a duplicate (2026-11-06). That rule ran before the
    reranker, so once a chunk was kept both of its neighbours were gone, whatever they said: on EnronQA it removed
    the answer passage in 17 of 46 wrong answers, often the passage the reranker would have ranked first.
    """
    kept: list[tuple[int, float]] = []
    seen_exact: set[tuple[str, str]] = set()
    kept_rows: list[tuple[str, str]] = []  # (document_id, own text)
    for rid, score in ordered:
        body = _own_text(chunks[rid])
        doc = chunks[rid].document_id
        norm = " ".join(body.split())
        if (doc, norm) in seen_exact:
            continue
        if any(prev_doc == doc and _is_near_duplicate(prev, body) for prev_doc, prev in kept_rows):
            continue
        seen_exact.add((doc, norm))
        kept_rows.append((doc, body))
        kept.append((rid, score))
    return kept


def _cap_per_document(
    ordered: list[tuple[int, float]], chunks: dict, cap: int
) -> list[tuple[int, float]]:
    """At most ``cap`` chunks per document_id, highest-ranked first. ``cap<=0`` is a no-op."""
    if cap <= 0:
        return list(ordered)
    kept: list[tuple[int, float]] = []
    counts: dict[str, int] = {}
    for rid, score in ordered:
        doc = chunks[rid].document_id
        n = counts.get(doc, 0)
        if n >= cap:
            continue
        counts[doc] = n + 1
        kept.append((rid, score))
    return kept


def _result_row(c, score: float | None) -> dict:
    """One chunk in /search's result shape (ranked results and the whole document alike)."""
    return {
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
        "primary_content": c.primary_content,
        "identity": c.identity,
        "meta": c.meta,
        "score": score,
    }


# The most chunks a whole document may hand back, whatever their size. Grounding numbers each part [1]–[k] and puts
# up to top_k ranked excerpts after them, and citation parsing (BE citationLadder, FE citedRefs) reads refs 1..99:
# 64 + 8 stays well inside. A short document cut into more chunks than this is served by ranked excerpts.
MAX_WHOLE_DOCUMENT_CHUNKS = 64


def _optional_whole_document_chars(v: object) -> int:
    """Body ``whole_document_chars``: absent/null/0 → off. A non-negative integer only (bool is not one)."""
    if v is None:
        return 0
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise GuardRejection(422, "whole_document_chars must be a non-negative integer",
                             "whole_document_chars は 0 以上の整数です")
    return min(v, MAX_DOCUMENT_TEXT_CHARS)


def _whole_document(store, document_id: str, limit: int) -> dict | None:
    """The top document in reading order, every chunk a citable row, when the text it shows fits ``limit`` chars.

    Same chunks as the Files preview (``NsStore.document_spine_rows``: no table-row projections, the vision reading
    of a re-read page instead of its OCR). Measured on each chunk's own text — what grounding shows — so the
    chunker's overlap is not counted twice. None when the document is longer: ranked excerpts serve it as before.
    """
    rows = store.document_spine_rows(document_id)
    if not rows or len(rows) > MAX_WHOLE_DOCUMENT_CHUNKS:
        return None
    chars = sum(len(_own_text(c)) for c in rows)
    if chars > limit:
        return None
    return {"document_id": document_id, "chars": chars, "chunks": [_result_row(c, None) for c in rows]}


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


def _table_neighbours_enabled(body: dict) -> bool:
    raw = body.get("expand_table_neighbours")
    if raw is False:
        return False
    if raw is True:
        return True
    return os.environ.get("SHINRAI_GBRAIN_TABLE_NEIGHBOURS", "1") != "0"


def _meta_nonneg_int(meta: object, key: str) -> int | None:
    if not isinstance(meta, dict):
        return None
    v = meta.get(key)
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    return None


def _neighbour_row_indexes(
    hit_indexes: set[int], available: list[int], radius: int, cap: int
) -> list[int]:
    wanted: set[int] = set()
    for h in hit_indexes:
        for i in range(h - radius, h + radius + 1):
            wanted.add(i)
    ordered = [i for i in available if i in wanted]
    if len(ordered) <= cap:
        return ordered
    ranked = sorted(ordered, key=lambda i: (min(abs(i - h) for h in hit_indexes), i))
    return sorted(ranked[:cap])


def _table_neighbour_expansion(store, results: list[dict]) -> list[dict]:
    """Surrounding table_row siblings for each hit. Additive — results/citations
    unchanged. Fail-soft: missing table_id / empty table → skip that hit."""
    groups: dict[tuple[str, int], dict] = {}
    for ref, r in enumerate(results, start=1):
        meta = r.get("meta")
        if not isinstance(meta, dict) or meta.get("block_type") != "table_row":
            continue
        did = r.get("document_id")
        tid = _meta_nonneg_int(meta, "table_id")
        ri = _meta_nonneg_int(meta, "row_index")
        if not isinstance(did, str) or not did or tid is None or ri is None:
            continue
        g = groups.setdefault(
            (did, tid),
            {
                "document_id": did,
                "table_id": tid,
                "hit_indexes": set(),
                "hit_refs": [],
                "hit_pairs": [],
                "best_row": None,
            },
        )
        g["hit_indexes"].add(ri)
        g["hit_refs"].append(ref)
        g["hit_pairs"].append((ref, ri))
        if g["best_row"] is None:
            g["best_row"] = ri
        path = r.get("section_path")
        if isinstance(path, str) and path.strip() and "section_path" not in g:
            g["section_path"] = path.strip()

    out: list[dict] = []
    for g in groups.values():
        siblings = store.table_row_chunks(g["document_id"], g["table_id"])
        by_index: dict[int, object] = {}
        for row in siblings:
            ri = _meta_nonneg_int(getattr(row, "meta", None), "row_index")
            if ri is None or ri in by_index:
                continue
            by_index[ri] = row
        if not by_index:
            continue
        keep = _neighbour_row_indexes(
            {g["best_row"]}, sorted(by_index), NEIGHBOUR_RADIUS, MAX_NEIGHBOUR_ROWS
        )
        if not keep:
            continue
        ref_for: dict[int, int] = {}
        for ref, ri in g["hit_pairs"]:
            if ri not in ref_for:
                ref_for[ri] = ref
        rows = []
        for ri in keep:
            row = by_index[ri]
            entry: dict = {
                "row_index": ri,
                "content": row.content,
                "hit": ri in g["hit_indexes"],
            }
            if ri in ref_for:
                entry["ref"] = ref_for[ri]
            rows.append(entry)
        available = sorted(by_index)
        truncated = len(available) > len(keep)
        out.append(
            {
                "document_id": g["document_id"],
                "table_id": g["table_id"],
                "section_path": g.get("section_path") or "",
                "hit_refs": g["hit_refs"],
                "rows": rows,
                "truncated": truncated,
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
        identity = _optional_identity(body.get("identity"))
        quality = _optional_quality(body.get("quality"))

        def work() -> dict:
            # The embed + BM25 input carries a document-identity header (card +
            # section trail) and an optional Stage 3.4 prefix; the STORED
            # content stays clean. Persist the same string as retrieval_text so
            # rerank cannot drift from the index.
            for r in rows:
                composed = _compose_retrieval_text(title, r, identity)
                r.retrieval_text = composed if composed != r.content else None
            index_texts = [r.retrieval_text if r.retrieval_text else r.content for r in rows]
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
                    document_id, title, source_kind, rows, embs, wakatis, sections,
                    identity=identity,
                    quality=quality,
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
            text = _clean_extracted_text("\n\n".join(contents))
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

    @app.post("/document/sections")
    async def document_sections(request: Request):
        """The deterministic section tree of one document, with per-section text.

        §5.2 exam coverage: Core attributes exam questions to source sections
        ("3 of 7 sections untested") from the SAME section rows Stage 5/6
        retrieval uses — no model, no new source of truth. Per-section text is
        the chunks inside the section's NESTED char span (`chunks_in_range`),
        capped per section. Empty for pre-migration / unstructured documents —
        the caller must report that as "no sections", never as full coverage.
        ns-gated EXACTLY like /document/text (defense-in-depth, fail-closed)."""
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        document_id = require_doc_id(body.get("document_id"))

        per_section_cap = 20_000

        def work() -> dict:
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                sections = store.sections_for_document(document_id)
                out = []
                for s in sections:
                    contents = store.chunks_in_range(document_id, s.char_start, s.char_end)
                    text = _clean_extracted_text("\n\n".join(contents)) if contents else ""
                    truncated = len(text) > per_section_cap
                    if truncated:
                        text = text[:per_section_cap]
                    out.append(
                        {
                            "section_id": s.section_id,
                            "parent_id": s.parent_id,
                            "level": s.level,
                            "heading": s.heading,
                            "section_path": s.section_path,
                            "char_start": s.char_start,
                            "char_end": s.char_end,
                            "text": text,
                            "truncated": truncated,
                        }
                    )
            finally:
                store.close()
            return {"ok": True, "document_id": document_id, "sections": out}

        return await run_in_threadpool(work)

    @app.post("/search")
    async def search(request: Request):
        body = await _json_body(request)
        tenant_id, product = require_ns(body.get("tenant_id"), body.get("product"))
        query = require_query(body.get("query"))
        top_k = clamp_top_k(body.get("top_k"))
        doc_filter = body.get("document_id")
        doc_filter = require_doc_id(doc_filter) if doc_filter is not None else None
        # A set of documents (a Corporate project's mail, files and transcripts): 1..MAX_SEARCH_DOC_IDS ids. A longer
        # list is refused, never trimmed — a silently shortened list would search part of the project and say nothing.
        doc_ids = _require_doc_ids(body.get("document_ids"), doc_filter)
        # Stage 5 knobs. expand_parents stays opt-in. min_score: body value
        # wins; omitted → env floor (default OFF).
        section_scope = _require_section_scope(body.get("section_id"), doc_filter)
        min_score = _optional_min_score(body.get("min_score"))
        if min_score is None:
            min_score = _configured_min_score()
        expand_parents = body.get("expand_parents") is True
        whole_document_chars = _optional_whole_document_chars(body.get("whole_document_chars"))
        suppress_dupes = body.get("suppress_duplicates") is not False  # default ON

        def work() -> dict:
            started = time.monotonic()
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
                qvec = None
                t = time.monotonic()
                try:
                    qvec = _limited(embed, search_embed_timeout_s()).embed([query])[0]
                except EmbedUnavailable as exc:
                    dense_used = False
                    logger.warning("search degrade: dense lane skipped (embed down): %s", exc)
                embed_s = time.monotonic() - t

                def _candidates(document_ids: list[str] | None = None):
                    dense_ids: list[int] = []
                    if qvec is not None:
                        dense_ids = [
                            rid
                            for rid, _ in store.dense_top(
                                qvec,
                                CANDIDATE_POOL,
                                doc_filter,
                                char_range,
                                document_ids=document_ids,
                            )
                        ]
                    bm25_ids = [
                        rid
                        for rid, _ in store.bm25_top(
                            fts_match_query(query),
                            CANDIDATE_POOL,
                            doc_filter,
                            char_range,
                            document_ids=document_ids,
                        )
                    ]
                    fused = rrf_fuse(dense_ids, bm25_ids, RERANK_POOL)
                    ch = store.fetch_chunks([rid for rid, _ in fused])
                    ord_ = [(rid, score) for rid, score in fused if rid in ch]
                    return ord_, ch

                ordered, chunks = _candidates(doc_ids)
                # Stage 6.2: optional document-then-chunk pass. Default OFF.
                # Explicit document_id / document_ids already scope the query — skip.
                if doc_first_enabled() and doc_filter is None and doc_ids is None and ordered:
                    picked = select_top_documents(ordered, chunks, query, doc_first_n())
                    if picked:
                        ordered2, chunks2 = _candidates(picked)
                        if ordered2:
                            ordered, chunks = ordered2, chunks2
                            logger.debug("doc-first kept %d docs", len(picked))
                # Duplicate suppression BEFORE rerank so the reranker never
                # spends its budget on repeats.
                if suppress_dupes:
                    ordered = _dedup_candidates(ordered, chunks)

                rerank_used = False
                rerank_s = 0.0
                final: list[tuple[int, float]] = ordered[:top_k]
                if ordered:
                    t = time.monotonic()
                    rr = _limited(rerank, search_rerank_timeout_s()).rerank(
                        query,
                        [_retrieval_text(chunks[rid].title, chunks[rid]) for rid, _ in ordered],
                        top_k,
                    )
                    rerank_s = time.monotonic() - t
                    if rr is not None:
                        final = [(ordered[i][0], score) for i, score in rr]
                        rerank_used = True
                # Stage 6.1 / 6.4: soft metadata boost AFTER rerank, BEFORE the
                # per-doc cap, so a numeric row can displace a cover page and
                # keep its slot. SHINRAI_GBRAIN_META_SCORE=0 disables.
                final = apply_meta_scores(final, chunks, query)
                if suppress_dupes:
                    final = _cap_per_document(final, chunks, PER_DOC_CAP)

                # Configurable evidence threshold → drives honest abstention.
                if min_score is not None:
                    final = [(rid, score) for rid, score in final if score >= min_score]

                results = [_result_row(chunks[rid], score) for rid, score in final]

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
                if whole_document_chars and results:
                    whole = _whole_document(store, results[0]["document_id"], whole_document_chars)
                    if whole is not None:
                        resp["whole_document"] = whole
                if _table_neighbours_enabled(body) and results:
                    neighbours = _table_neighbour_expansion(store, results)
                    if neighbours:
                        resp["table_neighbours"] = neighbours
                _log_if_slow("search", started, embed_s, dense_used, rerank_s, rerank_used if ordered else None)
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
            started = time.monotonic()
            store = NsStore(tenant_id, product, base_dir=data_dir)
            try:
                dense_used = True
                dense_ids: list[int] = []
                t = time.monotonic()
                try:
                    qvec = _limited(embed, search_embed_timeout_s()).embed([query])[0]
                    dense_ids = [rid for rid, _ in store.mem_dense_top(qvec, CANDIDATE_POOL)]
                except EmbedUnavailable as exc:
                    dense_used = False
                    logger.warning("recall degrade: dense lane skipped (embed down): %s", exc)
                embed_s = time.monotonic() - t
                bm25_ids = [rid for rid, _ in store.mem_bm25_top(fts_match_query(query), CANDIDATE_POOL)]
                fused = rrf_fuse(dense_ids, bm25_ids, RERANK_POOL)
                facts = store.mem_fetch([rid for rid, _ in fused])

                ordered = [(rid, score) for rid, score in fused if rid in facts]
                rerank_used = False
                rerank_s = 0.0
                final = ordered[:top_k]
                if ordered:
                    t = time.monotonic()
                    rr = _limited(rerank, search_rerank_timeout_s()).rerank(query, [facts[rid].content for rid, _ in ordered], top_k)
                    rerank_s = time.monotonic() - t
                    if rr is not None:
                        final = [(ordered[i][0], score) for i, score in rr]
                        rerank_used = True
                _log_if_slow("memory recall", started, embed_s, dense_used, rerank_s, rerank_used if ordered else None)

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
