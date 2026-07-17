"""JA char-bigram recall (INGEST-PLAN step 10) — order-insensitive.

Lineage: the G0/G3 harness (salvage/smoke_jp_scan.py + WS ~/g0eval, both
wiped — regenerated here). Strict CER is inflated by pypdf-vs-OCR
reading-order differences; multiset bigram recall measures CONTENT recovery
independent of order. stdlib-only by design (runs on any host, no venv).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    """NFKC + strip ALL whitespace — OCR and born-digital tokenize spacing
    differently; content comparison must not care."""
    return _WS.sub("", unicodedata.normalize("NFKC", text))


def char_bigrams(text: str) -> Counter:
    t = normalize(text)
    if len(t) < 2:
        return Counter([t] if t else [])
    return Counter(t[i : i + 2] for i in range(len(t) - 1))


def bigram_recall(ground_truth: str, hypothesis: str) -> float:
    """|bigrams(GT) ∩ bigrams(HYP)| / |bigrams(GT)| over multisets."""
    gt = char_bigrams(ground_truth)
    if not gt:
        return 1.0
    hyp = char_bigrams(hypothesis)
    hit = sum((gt & hyp).values())
    return hit / sum(gt.values())
