"""Outgoing HTTP payload definitions.

Strict models for structured responses and SSE.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class GenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    model: str
    text: str
    tokens: int
    finish_reason: str


class GenerateChunkSSE(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    sequence: int
    text: str
    tokens: int
    finish_reason: str | None = None


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: str
    components: dict[str, str]


class AdmissionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    outcome: str
    predicted_start_ms: int | None = None
    reason: str


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    code: str
    message: str
    request_id: str | None = None
    retry_after_ms: int | None = None


class EmbedResponse(BaseModel):
    """The vectors, whole.

    Not streamed, because they do not exist until the forward pass completes — promising
    incrementality the model cannot provide would be a protocol that lies about its own latency.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    dimensions: int
    embeddings: list[list[float]]
    tokens: int


class RerankResultItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    index: int
    relevance_score: float


class RerankResponse(BaseModel):
    """The scores, whole and in passage order.

    Not streamed, because they do not exist until the forward pass completes. Not sorted by
    relevance, because ranking is a presentation concern: the caller knows what it asked for
    and owns the decision of how to order the answer.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    results: list[RerankResultItem]
    tokens: int


class OcrResponse(BaseModel):
    """Extracted text, whole.

    Aggregated from ``Chunk``s rather than SSE: S3-M12 is an architectural proof of the kind,
    not a product document viewer that needs incremental display.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    request_id: str
    text: str
    tokens: int
