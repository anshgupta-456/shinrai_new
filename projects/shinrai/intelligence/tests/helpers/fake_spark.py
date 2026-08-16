"""Fake SparkClient for hermetic tests (no live Spark)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from sil.spark_client import SparkClient
from sil.spark_client.types import (
    EmbedResult,
    GenerateResult,
    OcrResult,
    RerankHit,
    RerankResult,
    SparkError,
    SparkRequestMeta,
)


class FakeSparkClient(SparkClient):
    """Duck-compatible SparkClient that never opens sockets."""

    def __init__(self) -> None:
        self.base_url = "http://fake.spark.test/"
        self.token = None
        self.timeout_s = 5.0
        self.embed_calls = 0
        self.generate_calls = 0
        self.rerank_calls = 0
        self.ocr_calls = 0
        self.cancel_calls: list[str] = []
        self.fail_embed_times = 0
        self.fail_embed_status = 500
        self.fail_rerank_times = 0
        self.fail_rerank_status = 500
        self.fail_generate_mid_stream = False
        self.generate_text = "ok"
        self.stream_delta_chars = 4
        self.stream_prefix = "partial"

    def health(self) -> dict[str, Any]:
        return {"ok": True, "fake": True}

    def embed(self, text: str, meta: SparkRequestMeta) -> EmbedResult:
        self.embed_calls += 1
        if self.fail_embed_times > 0:
            self.fail_embed_times -= 1
            raise SparkError(
                "transient",
                http_status=self.fail_embed_status,
                spark_code="transient",
                request_id=meta.idempotency_key,
                retry_after_ms=10 if self.fail_embed_status == 429 else None,
            )
        return EmbedResult(
            request_id=f"emb-{meta.idempotency_key}",
            dimensions=3,
            embeddings=((0.1, 0.2, 0.3),),
            tokens=1,
        )

    def rerank(self, query: str, passages: list[str], meta: SparkRequestMeta) -> RerankResult:
        self.rerank_calls += 1
        if self.fail_rerank_times > 0:
            self.fail_rerank_times -= 1
            raise SparkError(
                "transient",
                http_status=self.fail_rerank_status,
                spark_code="transient",
                request_id=meta.idempotency_key,
                retry_after_ms=10,
            )
        hits = tuple(RerankHit(index=i, score=1.0 - i * 0.1) for i in range(len(passages)))
        return RerankResult(request_id=f"rr-{meta.idempotency_key}", results=hits, tokens=1)

    def generate(
        self,
        prompt: str,
        meta: SparkRequestMeta,
        *,
        max_tokens: int = 512,
        on_delta: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> GenerateResult:
        del max_tokens
        self.generate_calls += 1
        if self.fail_generate_mid_stream:
            # Emit something first so the mid-stream path is genuinely mid-stream.
            if on_delta is not None:
                on_delta(self.stream_prefix)
            raise SparkError(
                "stream cut",
                http_status=502,
                spark_code="generate_mid_stream",
                request_id=f"gen-{meta.idempotency_key}",
            )
        text = self.generate_text or prompt
        if on_delta is not None:
            # Chunk so hermetic runs exercise incremental delivery, not one blob.
            width = max(1, self.stream_delta_chars)
            for start in range(0, len(text), width):
                if cancel is not None and cancel.is_set():
                    break
                on_delta(text[start : start + width])
        return GenerateResult(
            request_id=f"gen-{meta.idempotency_key}",
            model_alias=meta.alias,
            text=text,
            tokens=4,
        )

    def ocr(self, payload: dict[str, Any], meta: SparkRequestMeta) -> OcrResult:
        self.ocr_calls += 1
        return OcrResult(
            request_id=f"ocr-{meta.idempotency_key}",
            text=str(payload.get("text") or ""),
            tokens=1,
        )

    def cancel(self, request_id: str) -> None:
        self.cancel_calls.append(request_id)
