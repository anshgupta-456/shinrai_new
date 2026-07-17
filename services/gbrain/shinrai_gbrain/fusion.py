"""Reciprocal-Rank Fusion (DESIGN-V2 §1.3): k=60, 0.7 dense / 0.3 BM25.

RRF consumes RANKS only — bm25() raw scores and cosine values never mix
(they live on incomparable scales; that is the whole point of RRF).
"""
from __future__ import annotations

RRF_K = 60
W_DENSE = 0.7
W_BM25 = 0.3


def rrf_fuse(
    dense_ids: list[int],
    bm25_ids: list[int],
    limit: int,
    k: int = RRF_K,
    w_dense: float = W_DENSE,
    w_bm25: float = W_BM25,
) -> list[tuple[int, float]]:
    """Fuse two best-first rowid lists → [(rowid, rrf_score)] best-first.

    Deterministic tie-break: higher score, then dense rank, then rowid —
    a stable order regardless of dict insertion order.
    """
    scores: dict[int, float] = {}
    dense_rank: dict[int, int] = {}
    for rank, rid in enumerate(dense_ids):
        scores[rid] = scores.get(rid, 0.0) + w_dense / (k + rank + 1)
        dense_rank[rid] = rank
    for rank, rid in enumerate(bm25_ids):
        scores[rid] = scores.get(rid, 0.0) + w_bm25 / (k + rank + 1)
    ordered = sorted(
        scores.items(),
        key=lambda kv: (-kv[1], dense_rank.get(kv[0], 1 << 30), kv[0]),
    )
    return ordered[:limit]
