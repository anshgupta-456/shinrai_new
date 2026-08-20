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
# Katakana readings are Sudachi Mode-C folds of the English stopwords (W4.3):
# dropping only the Latin surface left "ホワット"/"フォー" in the MATCH string.
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "for", "in", "on", "at", "to", "from", "by", "with",
    "and", "or", "is", "was", "are", "were", "be", "been", "it", "its", "this",
    "that", "these", "those", "as", "what", "which", "who", "when", "where",
    "how", "did", "do", "does", "reported", "report", "according",
    "ザ", "オブ", "フォー", "フロム", "アンド", "ウィズ", "ホワット", "ハウ",
    "ディス", "ワー", "ビーン",
    "の", "は", "が", "を", "に", "へ", "と", "で", "も", "や", "から", "まで",
    "です", "ます", "した", "する", "ある", "いる", "こと", "もの",
    "?", "？", "。", "、", ".", ",", ":", "：", "!", "！", "(", ")", "（", "）",
})

# Consecutive Title-Case runs (Adventure Works Global) — legal-suffix names are
# also picked up via query_meta. Interrogative openers are not org names.
_TITLE_RUN = re.compile(
    r"\b[A-Z][A-Za-z0-9&'’.\-]*(?:\s+[A-Z][A-Za-z0-9&'’.\-]+)+\b"
)
_TITLE_NOISE = frozenset({
    "what", "how", "why", "when", "where", "who", "which", "whose",
    "the", "this", "that", "these", "those", "a", "an", "and", "or",
    "for", "in", "on", "at", "to", "from", "by", "with", "as", "is",
    "was", "are", "were", "did", "do", "does", "be",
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


def _phrase_spans(query: str) -> list[str]:
    """Org-name / Title-Case spans that should be FTS5 phrases (W4.3)."""
    if not query or not query.strip():
        return []
    from . import query_meta as qm

    found: list[str] = []
    for ent in qm.extract_query_meta(query).get("entities") or []:
        if isinstance(ent, str) and ent.strip():
            found.append(ent.strip())
    for rx in (qm._INC, qm._KK_AFTER, qm._KK_BEFORE):
        for m in rx.finditer(query):
            span = m.group(0).strip()
            if span:
                found.append(span)
    for m in _TITLE_RUN.finditer(query):
        raw = m.group(0).strip()
        words = raw.split()
        if not words:
            continue
        cleaned = [w.lower().strip(".,:;'+-") for w in words]
        if all(w in _STOPWORDS or w in _TITLE_NOISE for w in cleaned):
            continue
        found.append(raw)

    uniq: list[str] = []
    seen: set[str] = set()
    for span in sorted(found, key=lambda s: (-len(s), s.casefold())):
        key = span.casefold()
        if key in seen:
            continue
        if any(key != kept.casefold() and key in kept.casefold() for kept in uniq):
            continue
        seen.add(key)
        uniq.append(span)
    return uniq


def _ascii_phrase_tokens(span: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z'&.\-]*", span):
        t = w.lower().replace('"', '""').strip(".,:;")
        if not t or t in _STOPWORDS or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _wakati_phrase_tokens(span: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for w in wakati(span):
        t = w.replace('"', '""').strip()
        low = t.lower()
        if not t or low in _STOPWORDS or low in seen:
            continue
        seen.add(low)
        out.append(t)
    return out


def _fts_phrase_literals(query: str) -> list[str]:
    """Quoted FTS5 phrases: ASCII run + wakati run, each 2+ tokens.

    Sudachi folds many English proper nouns to katakana (Adventure → アドベンチャー)
    while leaving others latin (works). The index shadow is that mixed sequence,
    so the wakati phrase is what MATCHES; the ASCII phrase is fail-soft for
    chunks whose shadow kept the latin surface.
    """
    literals: list[str] = []
    seen: set[str] = set()
    for span in _phrase_spans(query):
        for tokens in (_ascii_phrase_tokens(span), _wakati_phrase_tokens(span)):
            if len(tokens) < 2:
                continue
            lit = '"' + " ".join(tokens) + '"'
            if lit in seen:
                continue
            seen.add(lit)
            literals.append(lit)
    return literals


def fts_match_query(query: str) -> str:
    """Build a SAFE FTS5 MATCH expression from a free-text query.

    Every token / phrase is double-quote-wrapped (embedded quotes doubled) so
    it can only ever parse as a string literal — FTS5 operator/syntax injection
    is structurally impossible. Numerics first, then multi-token proper-noun
    phrases (W4.3), then remaining unigrams. OR-joined and capped.
    Returns "" when the query yields no tokens (caller skips BM25).
    """
    tokens = _query_tokens(query)
    phrases = _fts_phrase_literals(query)
    parts: list[str] = []
    seen: set[str] = set()

    def _add(piece: str) -> None:
        if piece and piece not in seen:
            seen.add(piece)
            parts.append(piece)

    for t in tokens:
        if _NUMERIC.match(t):
            _add(f'"{t}"')
    for phrase in phrases:
        _add(phrase)
    for t in tokens:
        if not _NUMERIC.match(t):
            _add(f'"{t}"')
    return " OR ".join(parts[:_MAX_QUERY_TOKENS])
