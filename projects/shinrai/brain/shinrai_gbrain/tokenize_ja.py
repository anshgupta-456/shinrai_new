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

import re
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


# Ubiquitous tokens carry no discriminating signal but consume the OR budget and
# drag in every document in the namespace. BM25's IDF discounts them, yet with a
# bare OR they still decide which 40 candidates the lane even SEES. English +
# Japanese function words, plus the punctuation Sudachi emits as tokens.
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "for", "in", "on", "at", "to", "from", "by", "with",
    "and", "or", "is", "was", "are", "were", "be", "been", "it", "its", "this",
    "that", "these", "those", "as", "what", "which", "who", "when", "where",
    "how", "did", "do", "does", "reported", "report", "according",
    "の", "は", "が", "を", "に", "へ", "と", "で", "も", "や", "から", "まで",
    "です", "ます", "した", "する", "ある", "いる", "こと", "もの",
    "?", "？", "。", "、", ".", ",", ":", "：", "!", "！", "(", ")", "（", "）",
})

_NUMERIC = re.compile(r"^[0-9][0-9,.\-]*$")


def _query_tokens(query: str) -> list[str]:
    """Discriminating query tokens, most-selective first.

    Two problems this fixes (audit B7), both measured 2026-08-15 on a query whose
    answer was never retrieved:

      1. Sudachi normalises English to KATAKANA — "company" -> "カンパニー",
         "of" -> "オブ" — so an English query term could not lexically match the
         English text in the document. For a bilingual product where half the
         queries are English, that silently disabled much of the lexical lane.
         Raw ASCII runs from the ORIGINAL query are therefore added verbatim,
         alongside the Sudachi output (which is still what JA needs).
      2. A bare OR of every token let ubiquitous words decide the candidate set:
         "which OR of OR headcount OR employees OR 6351" pulled in every
         Executive Summary in the corpus while the one discriminating token —
         the figure — carried equal weight. Stopwords are dropped and numerics
         are ordered FIRST so they survive the token cap.
    """
    raw = [t.replace('"', '""') for t in wakati(query)]
    # ASCII words straight from the query, un-normalised, so EN matches EN text.
    raw += [w.replace('"', '""') for w in re.findall(r"[A-Za-z][A-Za-z'&.\-]*", query)]
    # Numerics with separators stripped, matching how wakati stores them.
    raw += [n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", query)]

    seen: set[str] = set()
    numeric: list[str] = []
    words: list[str] = []
    for t in raw:
        t = t.strip()
        low = t.lower()
        if not t or low in _STOPWORDS or low in seen:
            continue
        seen.add(low)
        (numeric if _NUMERIC.match(t) else words).append(t)
    # Most selective first: a figure identifies one document, a common noun does not.
    return (numeric + words)[:_MAX_QUERY_TOKENS]


def fts_match_query(query: str) -> str:
    """Build a SAFE FTS5 MATCH expression from a free-text query.

    Every token is double-quote-wrapped (embedded quotes doubled) so it can
    only ever parse as a string literal — FTS5 operator/syntax injection is
    structurally impossible. Tokens are deduped (order-preserving), capped,
    and OR-joined: BM25 ranks chunks sharing ANY query term (an AND join is
    too strict for long natural-language questions).
    Returns "" when the query yields no tokens (caller skips BM25).
    """
    parts = [f'"{t}"' for t in _query_tokens(query)]
    return " OR ".join(parts)
