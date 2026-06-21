"""Embedding model registry for GBrain.

This is an operator-facing registry, not a router. GBrain still talks to the
single local ``SHINRAI_EMBED_URL`` endpoint; the registry names the model the
operator has started there so namespace stores can reject mixed vector spaces.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass

EMBED_MODEL_ENV = "SHINRAI_EMBED_MODEL"
DEFAULT_EMBED_MODEL = "BAAI/bge-m3"


@dataclass(frozen=True)
class EmbeddingCandidate:
    model_id: str
    dimension: int | None
    status: str
    notes: str


CANDIDATES: tuple[EmbeddingCandidate, ...] = (
    EmbeddingCandidate(
        model_id="BAAI/bge-m3",
        dimension=1024,
        status="default",
        notes="Current production baseline: multilingual dense retrieval, lexical weights, and multi-vector support; paired with bge-reranker-v2-m3.",
    ),
    EmbeddingCandidate(
        model_id="LiquidAI/LFM2.5-Embedding-350M",
        dimension=1024,
        status="eval",
        notes="New dense multilingual bi-encoder candidate; small local footprint. Enable only after SHINRAI JA/EN recall eval lift.",
    ),
    EmbeddingCandidate(
        model_id="LiquidAI/LFM2.5-ColBERT-350M",
        dimension=128,
        status="eval",
        notes="Late-interaction candidate; not a drop-in dense-vector replacement without ColBERT index support.",
    ),
    EmbeddingCandidate(
        model_id="Qwen/Qwen3-Embedding-0.6B",
        dimension=1024,
        status="eval",
        notes="Instruction-aware multilingual candidate with 32k context; requires local serving and eval-gated switch.",
    ),
    EmbeddingCandidate(
        model_id="Qwen/Qwen3-Embedding-4B",
        dimension=2560,
        status="eval",
        notes="Higher-capacity instruction-aware multilingual candidate; larger vectors require full namespace reindex.",
    ),
)


def active_embedding_model() -> str:
    """Return the operator-declared embedding model for the local endpoint."""
    return (os.environ.get(EMBED_MODEL_ENV) or DEFAULT_EMBED_MODEL).strip() or DEFAULT_EMBED_MODEL


def registry_payload(*, active_dim: int | None = None) -> dict:
    active = active_embedding_model()
    return {
        "active_model": active,
        "active_dim": active_dim,
        "env": EMBED_MODEL_ENV,
        "candidates": [asdict(c) for c in CANDIDATES],
    }
