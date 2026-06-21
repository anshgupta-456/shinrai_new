"""The brain's ONLY two network dependencies (GBRAIN-PLAN §0):

  embed  — bge-m3 via llama.cpp        POST {base}/v1/embeddings
  rerank — bge-reranker via llama.cpp  POST {base}/v1/rerank

Both contracts verified LIVE on the WS 2026-06-10 (verify-state rule):
  /v1/embeddings {"input":[...]}            → {"data":[{"embedding":[...]}]}
  /v1/rerank {"query","documents","top_n"}  → {"results":[{"index","relevance_score"}]}

Zero LLM calls at query time; zero egress beyond these loopback/compose
endpoints. Failure semantics are the caller's honest-skip contract:
``EmbedClient`` RAISES (the caller decides 503-at-index vs BM25-only-at-query);
``RerankClient.rerank`` returns ``None`` (the caller keeps RRF order).
"""
from __future__ import annotations

import logging
import os

import httpx
import numpy as np

from shinrai_gbrain.embedding_registry import active_embedding_model

logger = logging.getLogger("shinrai-gbrain")

EMBED_URL_ENV = "SHINRAI_EMBED_URL"
RERANK_URL_ENV = "SHINRAI_RERANK_URL"

EMBED_BATCH = 32
EMBED_TIMEOUT_S = 60.0
RERANK_TIMEOUT_S = 30.0
# bge-m3 / llama.cpp embed context is 8K tokens; clip pathological inputs so
# one oversized table cell can't 500 the whole batch.
EMBED_MAX_CHARS = 6000
RERANK_MAX_CHARS = 4000


class EmbedUnavailable(Exception):
    """The embed backend failed — the caller chooses the honest degrade."""


class EmbedClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or os.environ.get(EMBED_URL_ENV, "")).rstrip("/")
        self.model_name = active_embedding_model()

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def embed(self, texts: list[str]) -> np.ndarray:
        """L2-normalized float32 matrix, row-aligned with ``texts``. Raises
        EmbedUnavailable on ANY failure (never returns a partial matrix)."""
        if not self.configured:
            raise EmbedUnavailable("SHINRAI_EMBED_URL not configured")
        vecs: list[list[float]] = []
        try:
            with httpx.Client(timeout=EMBED_TIMEOUT_S) as client:
                for start in range(0, len(texts), EMBED_BATCH):
                    batch = [t[:EMBED_MAX_CHARS] or " " for t in texts[start : start + EMBED_BATCH]]
                    res = client.post(f"{self.base_url}/v1/embeddings", json={"input": batch})
                    res.raise_for_status()
                    data = res.json().get("data")
                    if not isinstance(data, list) or len(data) != len(batch):
                        raise EmbedUnavailable("embed backend returned a malformed batch")
                    for item in data:
                        emb = item.get("embedding")
                        if not isinstance(emb, list) or not emb:
                            raise EmbedUnavailable("embed backend returned an empty vector")
                        vecs.append(emb)
        except EmbedUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 — network/json/HTTP, all one fate
            raise EmbedUnavailable(f"embed backend failed: {exc}") from exc
        mat = np.asarray(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        return mat / norms


class RerankClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or os.environ.get(RERANK_URL_ENV, "")).rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        """[(index, score)] best-first, or None on ANY failure (honest-skip)."""
        if not self.configured or not documents:
            return None
        try:
            with httpx.Client(timeout=RERANK_TIMEOUT_S) as client:
                res = client.post(
                    f"{self.base_url}/v1/rerank",
                    json={
                        "model": "shinrai-rerank",
                        "query": query[:RERANK_MAX_CHARS],
                        "documents": [d[:RERANK_MAX_CHARS] for d in documents],
                        "top_n": top_n,
                    },
                )
                res.raise_for_status()
                results = res.json().get("results")
                if not isinstance(results, list):
                    return None
                pairs: list[tuple[int, float]] = []
                for r in results:
                    idx = r.get("index")
                    score = r.get("relevance_score", r.get("score"))
                    if not isinstance(idx, int) or idx < 0 or idx >= len(documents):
                        return None  # malformed → skip the whole rerank, honestly
                    pairs.append((idx, float(score) if isinstance(score, (int, float)) else 0.0))
                pairs.sort(key=lambda p: -p[1])
                return pairs[:top_n]
        except Exception as exc:  # noqa: BLE001
            logger.warning("rerank backend failed (honest-skip to RRF order): %s", exc)
            return None
