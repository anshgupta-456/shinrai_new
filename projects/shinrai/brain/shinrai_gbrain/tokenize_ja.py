"""Sudachi-wakati tokenization for the FTS5 BM25 shadow (DESIGN-V2 §1.3).

Mode C (longest unit) + ``normalized_form()`` — JA surface variants (kana/
okurigana/old-new kanji spellings) collapse to one key, which is what makes
BM25 recall work on JA business text. EN/ASCII passes through as lowercased
word tokens (Sudachi handles latin runs natively).

Thread-safety: a SudachiPy ``Tokenizer`` is NOT thread-safe (same class of
bug as the P4·6 OCR engine finding). One process-wide instance behind a
lock — tokenization is microseconds; the lock is never the bottleneck.

Sudachi rejects inputs longer than ~49k bytes; we slice long text into
``_SLICE_CHARS`` pieces (chunks are ≤1000 chars normally; table markdown can
be long). Slicing at a fixed char boundary can split one word across two
slices — acceptable for a recall shadow, never load-bearing.
"""
from __future__ import annotations

import threading

_SLICE_CHARS = 8000
_MAX_QUERY_TOKENS = 50

_lock = threading.Lock()
_tokenizer = None
_split_mode = None


def _get_tokenizer():
    global _tokenizer, _split_mode
    if _tokenizer is None:
        from sudachipy import dictionary, tokenizer as sudachi_tokenizer

        _tokenizer = dictionary.Dictionary().create()
        _split_mode = sudachi_tokenizer.Tokenizer.SplitMode.C
    return _tokenizer, _split_mode


def wakati(text: str) -> list[str]:
    """Normalized tokens; whitespace/empty tokens dropped, ASCII lowercased."""
    out: list[str] = []
    tok, mode = _get_tokenizer()
    for start in range(0, len(text), _SLICE_CHARS):
        piece = text[start : start + _SLICE_CHARS]
        if not piece.strip():
            continue
        with _lock:
            morphemes = tok.tokenize(piece, mode)
            # materialize INSIDE the lock — a MorphemeList lazily reads the
            # tokenizer's internal buffer, which the next tokenize() overwrites
            for m in morphemes:
                normalized = m.normalized_form().strip()
                if not normalized:
                    normalized = m.surface().strip()
                if normalized:
                    out.append(normalized.lower())
    return out


def wakati_text(text: str) -> str:
    """The FTS5 shadow-column form: space-joined normalized tokens."""
    return " ".join(wakati(text))


def fts_match_query(query: str) -> str:
    """Build a SAFE FTS5 MATCH expression from a free-text query.

    Every token is double-quote-wrapped (embedded quotes doubled) so it can
    only ever parse as a string literal — FTS5 operator/syntax injection is
    structurally impossible. Tokens are deduped (order-preserving), capped,
    and OR-joined: BM25 ranks chunks sharing ANY query term (an AND join is
    too strict for long natural-language questions).
    Returns "" when the query yields no tokens (caller skips BM25).
    """
    seen: set[str] = set()
    parts: list[str] = []
    for t in wakati(query):
        t = t.replace('"', '""')
        if t in seen:
            continue
        seen.add(t)
        parts.append(f'"{t}"')
        if len(parts) >= _MAX_QUERY_TOKENS:
            break
    return " OR ".join(parts)
