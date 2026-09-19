"""Per-kind chunk size (Stage 5.3, opt-in).

Product default is the original ingest size: prose 1000 / overlap 200.
The tabular-450 router stays behind ``SHINRAI_INGEST_CHUNK_ROUTER=1``.
``SHINRAI_INGEST_CHUNK_MAX_CHARS`` still wins for the whole document.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from shinrai_ingest.chunker import _looks_like_table

PROSE_MAX = 1000
TABULAR_MAX = 450
TRANSCRIPT_MAX = 1500
TABLE_RATIO_MIN = 0.35

_SPREADSHEET = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv"}
_TRANSCRIPT = {".vtt", ".srt"}
_PARA = re.compile(r"\n\s*\n")


def table_char_ratio(text: str) -> float:
    """Char-mass fraction of paragraph blocks that sniff as tables."""
    if not text or not text.strip():
        return 0.0
    blocks = [b for b in _PARA.split(text) if b.strip()]
    if not blocks:
        return 0.0
    table_n = sum(len(b) for b in blocks if _looks_like_table(b))
    total = sum(len(b) for b in blocks)
    return table_n / total if total else 0.0


def choose_chunk_size(
    text: str,
    filename: str = "",
    source_kind: str = "",
) -> tuple[int, str, float]:
    """Return ``(max_chars, profile, table_char_ratio)``.

    Profiles: ``prose`` · ``tabular`` · ``transcript`` · ``override``.
    """
    ratio = table_char_ratio(text or "")
    override = _explicit_int("SHINRAI_INGEST_CHUNK_MAX_CHARS", 120, 4000)
    if override is not None:
        return override, "override", ratio
    if os.environ.get("SHINRAI_INGEST_CHUNK_ROUTER", "0") != "1":
        return PROSE_MAX, "prose", ratio
    ext = Path(filename or "").suffix.lower()
    kind = (source_kind or "").lower()
    if ext in _TRANSCRIPT or kind in {"meeting_transcript", "transcript", "asr"}:
        return TRANSCRIPT_MAX, "transcript", ratio
    if ext in _SPREADSHEET or kind == "csv" or ratio >= TABLE_RATIO_MIN:
        return TABULAR_MAX, "tabular", ratio
    return PROSE_MAX, "prose", ratio


def overlap_for(max_chars: int, configured: int) -> int:
    """Keep overlap from swallowing a small tabular chunk (cap at half)."""
    return max(0, min(configured, max_chars // 2))


def _explicit_int(name: str, lo: int, hi: int) -> int | None:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return None
    try:
        v = int(str(raw).strip())
    except ValueError:
        return None
    return max(lo, min(hi, v))
