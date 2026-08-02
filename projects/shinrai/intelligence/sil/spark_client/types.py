"""SparkClient request/response types — public gateway only (P4-M5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class SparkRequestMeta:
    """Common admit metadata. Alias only — never digests/GGUF paths."""

    alias: str
    idempotency_key: str
    cancel_token: str | None = None


@dataclass(frozen=True, slots=True)
class EmbedResult:
    request_id: str
    dimensions: int
    embeddings: tuple[tuple[float, ...], ...]
    tokens: int


@dataclass(frozen=True, slots=True)
class RerankHit:
    index: int
    score: float


@dataclass(frozen=True, slots=True)
class RerankResult:
    request_id: str
    results: tuple[RerankHit, ...]
    tokens: int


@dataclass(frozen=True, slots=True)
class GenerateResult:
    request_id: str
    model_alias: str
    text: str
    tokens: int
    mid_stream_error: bool = False


@dataclass(frozen=True, slots=True)
class OcrResult:
    request_id: str
    text: str
    tokens: int


@dataclass
class SparkError(Exception):
    message: str
    http_status: int = 500
    spark_code: str | None = None
    retry_after_ms: int | None = None
    request_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:  # noqa: D105
        return f"{self.http_status} {self.spark_code or 'spark_error'}: {self.message}"
