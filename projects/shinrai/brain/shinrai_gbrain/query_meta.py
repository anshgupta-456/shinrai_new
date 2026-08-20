"""Query-time metadata extract + bounded score adjust (Stage 6.1 / 6.4).

Deterministic, no LLM, no ingest import (GBrain is a separate package).
Boosts matching issuer / period / numeric rows; never hard-filters.
Missing identity or meta → multiplier 1.0 (fail-soft).
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any

logger = logging.getLogger("shinrai-gbrain")

# One table — tunables live here, not scattered through /search.
WEIGHTS: dict[str, float] = {
    "entity_match_doc": 0.10,
    "period_match_doc": 0.10,
    "wants_number_and_numbers": 0.05,
    "boilerplate": -0.10,
    "cover_numeric": -0.05,
    "low_ocr": -0.10,
}

_FY = re.compile(r"FY\s*(20\d{2})", re.IGNORECASE)
_NENDO = re.compile(r"(20\d{2})\s*年度")
_Q = re.compile(r"\bQ([1-4])\b")
_JP_Q = re.compile(r"第([1-4１-４])四半期")
_ZEN_Q = str.maketrans("１２３４", "1234")
_INC = re.compile(
    r"\b([A-Z][A-Za-z0-9&'’\-]+(?:\s+[A-Z][A-Za-z0-9&'’\-]+){0,6})\s+"
    r"(Inc\.|Ltd\.|L\.L\.C\.|G\.K\.|Corp\.|Co\.,?\s*Ltd\.?|LLC|GmbH|Corporation)(?!\w)"
)
# Stop at particles so "株式会社北風の決算" does not swallow the rest of the query.
_KK_AFTER = re.compile(r"((?:株式会社|㈱)\s*[^\s\n、。ののはがをにへでも]{2,40})")
_KK_BEFORE = re.compile(r"([^\s\n、。ののはがをにへでも]{2,40}\s*株式会社)")
_LEGAL_SUFFIX = re.compile(
    r"[\s　]*(?:Inc\.?|Ltd\.?|L\.L\.C\.?|G\.K\.?|Corp\.?|Co\.,?\s*Ltd\.?|"
    r"LLC|GmbH|Corporation|株式会社|㈱|有限会社|合同会社)\s*$",
    re.IGNORECASE,
)
_LEGAL_PREFIX = re.compile(r"^(?:株式会社|㈱|有限会社|合同会社)[\s　]*")
_WANTS_NUMBER = re.compile(
    r"(?i)(?:how\s+much|how\s+many|\bratio\b|\btotals?\b|\bamount\b|"
    r"いくら|合計|総額|金額|何[円件人名個]|[％%])"
)
_NUM = re.compile(
    r"(?<![A-Za-z0-9.])\(?[-+]?\d{1,12}(?:,\d{3})*(?:\.\d+)?\)?(?![A-Za-z0-9])"
)
_YEAR = re.compile(r"^(?:19|20)\d{2}$")


def meta_score_enabled() -> bool:
    return os.environ.get("SHINRAI_GBRAIN_META_SCORE", "1") != "0"


def extract_query_meta(query: str) -> dict[str, Any]:
    """Same signals as ingest Stage 3.3, over the query string only."""
    text = query or ""
    return {
        "entities": _entities(text),
        "dates": _dates(text),
        "wants_number": _wants_number(text),
    }


def score_multiplier(chunk: Any, q_meta: dict[str, Any], query: str) -> float:
    ident = getattr(chunk, "identity", None)
    ident = ident if isinstance(ident, dict) else {}
    meta = getattr(chunk, "meta", None)
    meta = meta if isinstance(meta, dict) else {}
    adj = 1.0
    if _entity_match(ident, q_meta, query):
        adj += WEIGHTS["entity_match_doc"]
    if _period_match(ident, q_meta):
        adj += WEIGHTS["period_match_doc"]
    numbers = meta.get("numbers")
    if q_meta.get("wants_number") and isinstance(numbers, list) and numbers:
        adj += WEIGHTS["wants_number_and_numbers"]
    if meta.get("block_type") == "boilerplate":
        adj += WEIGHTS["boilerplate"]
    pr = meta.get("position_ratio")
    if (
        q_meta.get("wants_number")
        and isinstance(pr, (int, float))
        and not isinstance(pr, bool)
        and float(pr) < 0.05
    ):
        adj += WEIGHTS["cover_numeric"]
    ocr = meta.get("ocr_confidence")
    if isinstance(ocr, (int, float)) and not isinstance(ocr, bool) and float(ocr) < 0.6:
        adj += WEIGHTS["low_ocr"]
    return adj


def apply_meta_scores(
    ordered: list[tuple[int, float]],
    chunks: dict,
    query: str,
) -> list[tuple[int, float]]:
    """Multiply rerank scores by the 6.4 table, then re-sort. Disabled → no-op."""
    if not meta_score_enabled() or not ordered:
        return ordered
    q_meta = extract_query_meta(query)
    scored: list[tuple[int, float]] = []
    changed = 0
    for rid, score in ordered:
        row = chunks.get(rid)
        adj = score_multiplier(row, q_meta, query) if row is not None else 1.0
        if adj != 1.0:
            changed += 1
        scored.append((rid, score * adj))
    scored.sort(key=lambda item: -item[1])
    if changed:
        logger.debug("meta-score adjusted %d/%d candidates", changed, len(ordered))
    return scored


def doc_first_enabled() -> bool:
    raw = os.environ.get("SHINRAI_BRAIN_DOC_FIRST")
    if raw is None:
        raw = os.environ.get("SHINRAI_GBRAIN_DOC_FIRST", "0")
    return str(raw).strip() == "1"


def doc_first_n() -> int:
    try:
        v = int(os.environ.get("SHINRAI_GBRAIN_DOC_FIRST_N", "3").strip())
    except (TypeError, ValueError):
        return 3
    return v if 1 <= v <= 10 else 3


def select_top_documents(
    ordered: list[tuple[int, float]],
    chunks: dict,
    query: str,
    n: int,
) -> list[str]:
    """Rank documents by sum of top-3 chunk scores, then Stage 6.1 identity boost."""
    if n <= 0 or not ordered:
        return []
    q_meta = extract_query_meta(query)
    scores_by_doc: dict[str, list[float]] = {}
    ident_by_doc: dict[str, dict] = {}
    for rid, score in ordered:
        row = chunks.get(rid)
        if row is None:
            continue
        did = getattr(row, "document_id", None)
        if not isinstance(did, str) or not did:
            continue
        scores_by_doc.setdefault(did, []).append(float(score))
        ident = getattr(row, "identity", None)
        if did not in ident_by_doc and isinstance(ident, dict):
            ident_by_doc[did] = ident
    ranked: list[tuple[str, float]] = []
    for did, scores in scores_by_doc.items():
        agg = sum(sorted(scores, reverse=True)[:3])
        ident = ident_by_doc.get(did) or {}
        if _entity_match(ident, q_meta, query):
            agg *= 1.0 + WEIGHTS["entity_match_doc"]
        if _period_match(ident, q_meta):
            agg *= 1.0 + WEIGHTS["period_match_doc"]
        ranked.append((did, agg))
    ranked.sort(key=lambda kv: (-kv[1], kv[0]))
    return [did for did, _ in ranked[:n]]


def _entities(text: str) -> list[str]:
    found: list[str] = []
    for m in _INC.finditer(text):
        found.append(m.group(0).strip())
    for m in _KK_AFTER.finditer(text):
        found.append(m.group(1).strip())
    for m in _KK_BEFORE.finditer(text):
        found.append(m.group(1).strip())
    return _uniq(found)


def _dates(text: str) -> list[str]:
    found: list[str] = []
    for m in _FY.finditer(text):
        found.append(f"FY{m.group(1)}")
    for m in _NENDO.finditer(text):
        found.append(f"FY{m.group(1)}")
        found.append(f"{m.group(1)}年度")
    for m in _Q.finditer(text):
        found.append(f"Q{m.group(1)}")
    for m in _JP_Q.finditer(text):
        found.append(f"Q{m.group(1).translate(_ZEN_Q)}")
    return _uniq(found)


def _wants_number(text: str) -> bool:
    if _WANTS_NUMBER.search(text):
        return True
    for m in _NUM.findall(text):
        core = m.strip().strip("()+-")
        if core and not _YEAR.fullmatch(core):
            return True
    return False


def _issuer_stem(name: str) -> str:
    s = _LEGAL_PREFIX.sub("", name.strip())
    s = _LEGAL_SUFFIX.sub("", s)
    return s.strip()


def _entity_match(ident: dict, q_meta: dict[str, Any], query: str) -> bool:
    issuer = ident.get("issuer")
    if not isinstance(issuer, str) or not issuer.strip():
        return False
    q = query.lower()
    iss = issuer.strip()
    if iss.lower() in q:
        return True
    stem = _issuer_stem(iss)
    if len(stem) >= 2 and stem.lower() in q:
        return True
    for ent in q_meta.get("entities") or []:
        if not isinstance(ent, str):
            continue
        el = ent.lower()
        if el in iss.lower() or iss.lower() in el:
            return True
        es = _issuer_stem(ent)
        if es and stem and es.lower() == stem.lower():
            return True
    return False


def _period_match(ident: dict, q_meta: dict[str, Any]) -> bool:
    period = ident.get("period")
    if not isinstance(period, dict):
        return False
    dates = [d.upper() if isinstance(d, str) else "" for d in (q_meta.get("dates") or [])]
    dates = [d for d in dates if d]
    fy = period.get("fy")
    quarter = period.get("quarter")
    query_fys = {d for d in dates if d.startswith("FY") or d.endswith("年度")}
    query_qs = {d for d in dates if len(d) == 2 and d.startswith("Q")}
    fy_hit = False
    if isinstance(fy, int) and not isinstance(fy, bool):
        fy_hit = f"FY{fy}" in dates or f"{fy}年度" in dates
    q_hit = False
    if isinstance(quarter, str) and quarter.strip():
        q_hit = quarter.strip().upper() in dates
    if query_fys and isinstance(fy, int) and not fy_hit:
        return False
    if query_qs and isinstance(quarter, str) and quarter.strip() and not q_hit:
        return False
    return fy_hit or q_hit


def _uniq(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
