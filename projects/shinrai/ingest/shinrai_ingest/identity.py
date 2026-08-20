"""Deterministic document identity card (Stage 4 / audit B2).

Extracted once from the first page (or the opening span when the parser
emits no page segments). The card feeds GBrain ``retrieval_text`` and the
grounding excerpt label. It is NEVER prepended to chunk ``content`` and
never owns geometry (TRUST).

Ladder for this slice: deterministic regex only. No LLM. Filename stem is
an explicit ``filename_fallback`` when the body has no issuer.
"""
from __future__ import annotations

import re
from pathlib import Path

from shinrai_ingest.types import TextSegment

_MAX_FIELD = 200
_FIRST_PAGE_CHARS = 2500

_LABELED = re.compile(
    r"(?:会社名|発行者|発行会社|事業者名|Issuer|Company(?:\s+name)?)\s*[:：]\s*"
    r"([^\n]{2,80})",
    re.IGNORECASE,
)
_KK_AFTER = re.compile(r"((?:株式会社|㈱)\s*[^\s\n、。]{2,40})")
_KK_BEFORE = re.compile(r"([^\s\n、。]{2,40}\s*株式会社)")
_INC = re.compile(
    r"\b([A-Z][A-Za-z0-9&'’\-]+(?:\s+[A-Z][A-Za-z0-9&'’\-]+){0,6})\s+"
    r"(Inc\.|Ltd\.|L\.L\.C\.|G\.K\.|Corp\.|Co\.,?\s*Ltd\.?|LLC|GmbH|Corporation)(?!\w)"
)

_FY = re.compile(r"\bFY\s*(20\d{2})\b", re.IGNORECASE)
_Q = re.compile(r"\bQ([1-4])\b")
_NENDO = re.compile(r"(20\d{2})\s*年度")
_JP_Q = re.compile(r"第([1-4１-４])四半期")
_ZEN_Q = str.maketrans("１２３４", "1234")

_PERIOD_LINE = re.compile(
    r"^(?:FY\s*20\d{2}|20\d{2}\s*年度)(?:\s*(?:Q[1-4]|第[1-4１-４]四半期))?$",
    re.IGNORECASE,
)
_PAGE_NUM = re.compile(r"^\d{1,4}$")
_SENTENCE_END = re.compile(r"[.。．!?？！]$")
_CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")

_DOC_TYPES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"請求書|invoice", re.IGNORECASE), "invoice"),
    (re.compile(r"見積", re.IGNORECASE), "quotation"),
    (re.compile(r"契約|contract", re.IGNORECASE), "contract"),
    (re.compile(r"議事録|minutes", re.IGNORECASE), "minutes"),
    (re.compile(r"規程|policy", re.IGNORECASE), "policy"),
    (re.compile(r"仕様|spec(?:ification)?s?", re.IGNORECASE), "spec"),
    (re.compile(r"四半期|investor\s+relations|annual\s+report|報告書", re.IGNORECASE), "report"),
]


def extract_identity(
    text: str,
    filename: str = "",
    page_segments: list[TextSegment] | None = None,
) -> dict:
    """Return a JSON-serializable identity card. Always a dict (never None)."""
    page = _first_page_text(text or "", page_segments)
    issuer = _issuer(page)
    period = _period(page)
    title_text = _title_text(page, issuer)
    doc_type = _doc_type(page)
    lang = "ja" if _CJK.search(page) else "en"

    out: dict = {"lang": lang}
    if issuer:
        out["issuer"] = issuer[:_MAX_FIELD]
    if title_text:
        out["title_text"] = title_text[:_MAX_FIELD]
    if period:
        out["period"] = period
    if doc_type:
        out["doc_type"] = doc_type

    if issuer:
        out["source"] = "deterministic"
        out["confidence"] = 0.88 if (period or title_text) else 0.65
        return out

    stem = Path(filename or "upload").stem.strip() or "upload"
    out["title_text"] = stem[:_MAX_FIELD]
    out["source"] = "filename_fallback"
    out["confidence"] = 0.3
    return out


def _first_page_text(text: str, page_segments: list[TextSegment] | None) -> str:
    if page_segments:
        pages = [s for s in page_segments if s.kind == "page"]
        if pages:
            p0 = min(pages, key=lambda s: s.index)
            lo = max(0, p0.char_start)
            hi = max(lo, p0.char_end)
            return text[lo:hi]
    return text[:_FIRST_PAGE_CHARS]


def _issuer(page: str) -> str | None:
    labeled = _LABELED.search(page)
    if labeled:
        name = labeled.group(1).strip().strip("\"'「」『』")
        if 2 <= len(name) <= _MAX_FIELD:
            return name
    inc = _INC.search(page)
    if inc:
        return f"{inc.group(1).strip()} {inc.group(2).strip()}"
    kk = _KK_AFTER.search(page) or _KK_BEFORE.search(page)
    if kk:
        return re.sub(r"\s+", "", kk.group(1).strip())
    return None


def _period(page: str) -> dict | None:
    fy: int | None = None
    quarter: str | None = None
    m_fy = _FY.search(page) or _NENDO.search(page)
    if m_fy:
        fy = int(m_fy.group(1))
    m_q = _Q.search(page) or _JP_Q.search(page)
    if m_q:
        quarter = f"Q{m_q.group(1).translate(_ZEN_Q)}"
    if fy is None and quarter is None:
        return None
    out: dict = {}
    if fy is not None:
        out["fy"] = fy
    if quarter is not None:
        out["quarter"] = quarter
    return out


def _title_text(page: str, issuer: str | None) -> str | None:
    for raw in page.splitlines():
        line = raw.strip()
        if not (4 <= len(line) <= 80):
            continue
        if _PAGE_NUM.match(line) or _PERIOD_LINE.match(line):
            continue
        if _SENTENCE_END.search(line):
            continue
        if issuer and (line == issuer or line.replace(" ", "") == issuer.replace(" ", "")):
            continue
        if _LABELED.match(line):
            continue
        return line
    return None


def _doc_type(page: str) -> str | None:
    for pat, kind in _DOC_TYPES:
        if pat.search(page):
            return kind
    return None
