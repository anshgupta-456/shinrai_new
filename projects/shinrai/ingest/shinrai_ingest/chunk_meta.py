"""Deterministic per-chunk metadata (Stage 3.1–3.3).

stdlib + regex only. Never calls a model, never egresses, never mutates
cited ``content`` or geometry. Existing table-row meta (block_type /
row_label) wins; this layer fills the envelope around it.
"""
from __future__ import annotations

import os
import re

from shinrai_ingest.chunker import Chunk, _KV, _looks_like_email_header
from shinrai_ingest.types import TextSegment

_CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_NUM = re.compile(
    r"(?<![A-Za-z0-9.])\(?[-+]?\d{1,12}(?:,\d{3})*(?:\.\d+)?\)?(?![A-Za-z0-9])"
)
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_FY = re.compile(r"FY\s*(20\d{2})", re.IGNORECASE)
_NENDO = re.compile(r"(20\d{2})\s*年度")
_Q = re.compile(r"\bQ([1-4])\b")
_JP_Q = re.compile(r"第([1-4１-４])四半期")
_ZEN_Q = str.maketrans("１２３４", "1234")
_CCY = re.compile(r"\b(USD|JPY|EUR)\b|円|＄|\$|€|ドル")
_LIST = re.compile(r"^\s*(?:[-*・•]|\d+[.)、])\s+\S")
_BLOCK_KEEP = frozenset({"table", "table_row", "heading", "caption", "boilerplate"})
_CCY_MAP = {"$": "USD", "＄": "USD", "€": "EUR", "円": "JPY", "ドル": "USD"}


def annotate_chunks(
    chunks: list[Chunk],
    identity: dict | None = None,
    *,
    source_kind: str = "text",
    ocr_used: bool = False,
    page_segments: list[TextSegment] | None = None,
    text: str = "",
) -> list[Chunk]:
    """Fill Stage-3 meta on every chunk. ``SHINRAI_INGEST_CHUNK_META=0`` no-ops."""
    if os.environ.get("SHINRAI_INGEST_CHUNK_META", "1") == "0":
        return chunks
    n = len(chunks)
    page_lens = _page_lengths(text, page_segments)
    for ch in chunks:
        ch.meta = extract_chunk_meta(
            ch,
            identity=identity,
            chunks_total=n,
            source_kind=source_kind,
            ocr_used=ocr_used,
            page_lens=page_lens,
        )
    return chunks


def extract_chunk_meta(
    chunk: Chunk,
    identity: dict | None = None,
    chunks_total: int = 1,
    source_kind: str = "text",
    ocr_used: bool = False,
    page_lens: dict[int, int] | None = None,
) -> dict:
    """µs/chunk envelope. Reproducible. Never touches ``chunk.content``."""
    body = chunk.primary_content or chunk.content or ""
    existing = dict(chunk.meta or {})
    scan = body
    label = existing.get("row_label")
    if isinstance(label, str) and label.strip():
        scan = f"{body}\n{label}"
    ident = identity if isinstance(identity, dict) else {}
    total = chunks_total if chunks_total > 0 else 1

    block = existing.get("block_type")
    if block not in _BLOCK_KEEP:
        block = _block_type(body)

    out: dict = dict(existing)
    out["block_type"] = block
    out["chunks_total"] = total
    idx = chunk.index if isinstance(chunk.index, int) and chunk.index >= 0 else 0
    out["position_ratio"] = round(idx / total, 4)
    out["source_lane"] = "ocr" if ocr_used or "ocr" in (source_kind or "") else "deterministic"
    out["lang"] = "ja" if _CJK.search(body) else (ident.get("lang") if ident.get("lang") in ("ja", "en") else "en")

    heading = existing.get("heading_local")
    if not (isinstance(heading, str) and heading.strip()) and chunk.section_path:
        heading = chunk.section_path.split(" › ")[-1].strip()
    if isinstance(heading, str) and heading.strip():
        out["heading_local"] = heading.strip()[:200]

    nums = _uniq([*(existing.get("numbers") or []), *_numbers(scan)])
    if nums:
        out["numbers"] = nums[:32]
    dates = _uniq(_dates(scan))
    if dates:
        out["dates"] = dates[:16]
    ccys = _uniq(_currencies(scan))
    if ccys:
        out["currencies"] = ccys[:8]
    units = _uniq(_units(scan))
    if units:
        out["units"] = units[:16]
    ents = _uniq(_entities(body, ident))
    if ents:
        out["entities"] = ents[:16]

    if page_lens and isinstance(chunk.page_start, int) and chunk.page_start in page_lens:
        out["char_density"] = int(page_lens[chunk.page_start])
    return out


def _block_type(body: str) -> str:
    lines = [ln for ln in body.splitlines() if ln.strip()]
    if _looks_like_email_header(body):
        return "prose"  # a message under its header, not a form line (chunker.py)
    if len(lines) >= 2:
        thr = max(2, (len(lines) + 1) // 2)
        if sum(1 for ln in lines if _LIST.match(ln)) >= thr:
            return "list"
        if sum(1 for ln in lines if _KV.match(ln)) >= thr:
            return "kv"
    elif len(lines) == 1 and _KV.match(lines[0]):
        return "kv"
    return "prose"


def _numbers(body: str) -> list[str]:
    found: list[str] = []
    for m in _NUM.findall(body):
        token = m.strip()
        core = token.strip("()+-")
        if not core or _YEAR.fullmatch(core):
            continue
        found.append(core)
    return _uniq(found)


def _dates(body: str) -> list[str]:
    found: list[str] = []
    for m in _FY.finditer(body):
        found.append(f"FY{m.group(1)}")
    for m in _NENDO.finditer(body):
        found.append(f"FY{m.group(1)}")
        found.append(f"{m.group(1)}年度")
    for m in _Q.finditer(body):
        found.append(f"Q{m.group(1)}")
    for m in _JP_Q.finditer(body):
        found.append(f"Q{m.group(1).translate(_ZEN_Q)}")
    return _uniq(found)


def _currencies(body: str) -> list[str]:
    found: list[str] = []
    for m in _CCY.finditer(body):
        raw = m.group(0)
        found.append(_CCY_MAP.get(raw, raw))
    return _uniq(found)


def _units(body: str) -> list[str]:
    found: list[str] = []
    if re.search(r"\bmillion\b", body, re.IGNORECASE):
        found.append("million")
        if re.search(r"\bUSD\b|\$", body):
            found.append("million USD")
    if re.search(r"\bbillion\b", body, re.IGNORECASE):
        found.append("billion")
    if "百万" in body:
        found.append("百万")
        if "ドル" in body:
            found.append("百万ドル")
    if "億" in body:
        found.append("億")
    if "兆" in body:
        found.append("兆")
    if "%" in body or "％" in body:
        found.append("%")
    if re.search(r"\bUSD\s*mm\b", body, re.IGNORECASE):
        found.append("USD mm")
    return _uniq(found)


def _entities(body: str, identity: dict) -> list[str]:
    issuer = identity.get("issuer")
    if not isinstance(issuer, str) or len(issuer.strip()) < 3:
        return []
    name = issuer.strip()
    compact = re.sub(r"\s+", "", name)
    hay = body
    hay_c = re.sub(r"\s+", "", body)
    if name.lower() in hay.lower() or compact in hay_c:
        return [name]
    return []


def _page_lengths(text: str, segments: list[TextSegment] | None) -> dict[int, int]:
    if not segments:
        return {}
    out: dict[int, int] = {}
    for s in segments:
        if s.kind == "page":
            out[s.index + 1] = max(0, int(s.char_end) - int(s.char_start))
    return out


def _uniq(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        if not isinstance(raw, str):
            continue
        s = raw.strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out
