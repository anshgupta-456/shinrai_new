"""HTTP SparkClient — public gateway URLs only. Never imports spark.*."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from typing import Any, Final
from urllib.parse import urljoin

from sil.errors import ConfigError, ValidationError
from sil.spark_client.types import (
    EmbedResult,
    GenerateResult,
    OcrResult,
    RerankHit,
    RerankResult,
    SparkError,
    SparkRequestMeta,
)

_SSE_DONE: Final = object()
"""Sentinel for the SSE `[DONE]` terminator (distinct from 'no event here')."""


def _decode_sse_block(data_lines: list[str]) -> dict[str, Any] | object | None:
    """Decode one SSE block's ``data:`` lines into an event."""
    if not data_lines:
        return None
    payload = "\n".join(data_lines)
    if payload == "[DONE]":
        return _SSE_DONE
    try:
        obj = json.loads(payload)
    except json.JSONDecodeError:
        return {"content": payload}
    return obj if isinstance(obj, dict) else None


def _assert_safe_alias(alias: str) -> None:
    if not alias or "/" in alias or "\\" in alias or alias.endswith(".gguf"):
        raise ValidationError(
            "sil.routing.unsafe_alias",
            f"Spark alias must not be a path/digest: {alias!r}",
            field="alias",
        )
    if "digest" in alias.lower():
        raise ValidationError(
            "sil.intent.digest_forbidden",
            "digest material forbidden in Spark alias",
            field="alias",
        )


class SparkClient:
    """Typed wrappers for /v1/generate|embed|rerank|ocr + cancel + health."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        timeout_s: float | None = None,
    ) -> None:
        if base_url is not None:
            url = base_url.strip()
        else:
            url = os.environ.get("SIL_SPARK_BASE_URL", "").strip()
        if not url:
            raise ConfigError(
                "sil.spark.not_configured",
                "SIL_SPARK_BASE_URL is required for SparkClient",
            )
        if not url.startswith("http://") and not url.startswith("https://"):
            raise ConfigError(
                "sil.spark.bad_url",
                "SIL_SPARK_BASE_URL must be http(s)",
            )
        self.base_url = url.rstrip("/") + "/"
        resolved_token: str | None = token
        if resolved_token is None:
            resolved_token = os.environ.get("SIL_SPARK_TOKEN", "").strip() or None
        self.token = resolved_token
        if timeout_s is None:
            timeout_s = float(os.environ.get("SIL_SPARK_TIMEOUT_S", "30"))
        self.timeout_s = timeout_s

    def health(self) -> dict[str, Any]:
        return self._json("GET", "health")

    def embed(self, text: str, meta: SparkRequestMeta) -> EmbedResult:
        _assert_safe_alias(meta.alias)
        # Spark EmbedRequest (extra=forbid): model, input, workload_class?, session_id?
        body: dict[str, Any] = {
            "model": meta.alias,
            "input": text,
            "workload_class": "interactive",
            "session_id": meta.idempotency_key,
        }
        raw = self._json("POST", "v1/embed", body=body)
        if raw.get("outcome") == "queue" or (
            "embeddings" not in raw and "data" not in raw and "dimensions" not in raw
        ):
            raise SparkError(
                "embed returned admission/queue payload instead of vectors "
                "(Spark /v1/embed must await QUEUE like /v1/generate)",
                http_status=502,
                spark_code="embed_incomplete",
                request_id=str(raw.get("request_id") or meta.idempotency_key),
            )
        emb = raw.get("embeddings") or raw.get("data") or []
        vectors: list[tuple[float, ...]] = []
        if isinstance(emb, list):
            for row in emb:
                if isinstance(row, dict) and "embedding" in row:
                    vectors.append(tuple(float(x) for x in row["embedding"]))
                elif isinstance(row, list):
                    vectors.append(tuple(float(x) for x in row))
        dims = int(raw.get("dimensions") or (len(vectors[0]) if vectors else 0))
        return EmbedResult(
            request_id=str(raw.get("request_id") or meta.idempotency_key),
            dimensions=dims,
            embeddings=tuple(vectors),
            tokens=int(raw.get("tokens") or 0),
        )

    def rerank(self, query: str, passages: list[str], meta: SparkRequestMeta) -> RerankResult:
        _assert_safe_alias(meta.alias)
        # Spark RerankRequest (extra=forbid): model, query, passages, workload_class?, session_id?
        body: dict[str, Any] = {
            "model": meta.alias,
            "query": query,
            "passages": passages,
            "workload_class": "interactive",
            "session_id": meta.idempotency_key,
        }
        raw = self._json("POST", "v1/rerank", body=body)
        if raw.get("outcome") == "queue" or "results" not in raw:
            raise SparkError(
                "rerank returned admission/queue payload instead of scores "
                "(Spark /v1/rerank must await QUEUE like /v1/generate)",
                http_status=502,
                spark_code="rerank_incomplete",
                request_id=str(raw.get("request_id") or meta.idempotency_key),
            )
        hits_raw = raw.get("results") or []
        hits: list[RerankHit] = []
        if isinstance(hits_raw, list):
            for h in hits_raw:
                if not isinstance(h, dict):
                    continue
                hits.append(
                    RerankHit(
                        index=int(h.get("index", 0)),
                        score=float(h.get("relevance_score") or h.get("score") or 0.0),
                    )
                )
        return RerankResult(
            request_id=str(raw.get("request_id") or meta.idempotency_key),
            results=tuple(hits),
            tokens=int(raw.get("tokens") or 0),
        )

    def generate(
        self,
        prompt: str,
        meta: SparkRequestMeta,
        *,
        max_tokens: int = 512,
        on_delta: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> GenerateResult:
        """Stream SSE generate, aggregating text (design §16).

        ``on_delta`` is invoked for each decoded delta as it arrives, so callers
        can emit incremental ``token`` frames instead of one blob at the end.
        ``cancel`` is checked between frames, which is what bounds cancellation
        to roughly one decode step rather than a whole generation.
        """
        _assert_safe_alias(meta.alias)
        # Spark GenerateRequest (extra=forbid): model, prompt, max_tokens, stream,
        # workload_class, session_id, stop — never messages/idempotency_key/cancel_token.
        body: dict[str, Any] = {
            "model": meta.alias,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "stream": True,
            "workload_class": "interactive",
            "session_id": meta.idempotency_key,
            "stop": [],
        }
        text_parts: list[str] = []
        request_id = meta.idempotency_key
        tokens = 0
        mid_stream = False
        try:
            for event in self._sse_stream("POST", "v1/generate", body=body, cancel=cancel):
                if "request_id" in event:
                    request_id = str(event["request_id"])
                finish = event.get("finish_reason") or event.get("finish")
                if finish in {"error", "ERROR"}:
                    mid_stream = bool(text_parts)
                    raise SparkError(
                        str(event.get("error") or f"generate finish_reason={finish}"),
                        http_status=502,
                        # Once deltas have been emitted the caller has already seen
                        # partial output; the executor keys its no-retry decision off
                        # this code, so it must reflect mid-stream truthfully.
                        spark_code="generate_mid_stream" if mid_stream else "generate_error",
                        request_id=request_id,
                    )
                delta = event.get("delta") or event.get("content") or event.get("text")
                if isinstance(delta, str) and delta:
                    text_parts.append(delta)
                    if on_delta is not None:
                        on_delta(delta)
                if event.get("tokens") is not None:
                    # Spark's GenerateChunkSSE.tokens is the count for THIS chunk
                    # (engine runner: tokens = min(tokens_per_chunk, budget - emitted)),
                    # not a running total. Overwriting reported only the last chunk,
                    # so sil_tokens_out_total under-counted a whole generation.
                    # The non-SSE JSON path yields a single aggregate event, so
                    # summing is correct there too.
                    tokens += int(event["tokens"])
                if event.get("error"):
                    mid_stream = bool(text_parts)
                    raise SparkError(
                        str(event.get("error")),
                        http_status=502,
                        spark_code="generate_mid_stream" if mid_stream else "generate_error",
                        request_id=request_id,
                    )
        except SparkError:
            if text_parts:
                mid_stream = True
            raise
        except Exception as exc:
            if text_parts:
                mid_stream = True
                raise SparkError(
                    str(exc),
                    http_status=502,
                    spark_code="generate_mid_stream",
                    request_id=request_id,
                ) from exc
            raise
        return GenerateResult(
            request_id=request_id,
            model_alias=meta.alias,
            text="".join(text_parts),
            tokens=tokens,
            mid_stream_error=mid_stream,
        )

    def ocr(self, payload: dict[str, Any], meta: SparkRequestMeta) -> OcrResult:
        _assert_safe_alias(meta.alias)
        # Spark OcrRequest (extra=forbid): model, input, workload_class?, session_id?
        text_in = str(payload.get("input") or payload.get("text") or "")
        body: dict[str, Any] = {
            "model": meta.alias,
            "input": text_in,
            "workload_class": "interactive",
            "session_id": meta.idempotency_key,
        }
        raw = self._json("POST", "v1/ocr", body=body)
        return OcrResult(
            request_id=str(raw.get("request_id") or meta.idempotency_key),
            text=str(raw.get("text") or ""),
            tokens=int(raw.get("tokens") or 0),
        )

    def cancel(self, request_id: str) -> None:
        if not request_id.strip():
            raise ValidationError(
                "sil.spark.bad_cancel",
                "cancel requires request_id",
                field="request_id",
            )
        try:
            self._json("POST", "v1/cancel", body={"request_id": request_id})
        except SparkError as exc:
            # Cancel is best-effort; 404 means already gone.
            if exc.http_status in {404, 409}:
                return
            raise

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _json(
        self, method: str, path: str, *, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            urljoin(self.base_url, path),
            data=data,
            headers=self._headers(),
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                if not raw:
                    return {}
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise SparkError("non-object JSON from Spark", http_status=502)
                return parsed
        except urllib.error.HTTPError as exc:
            retry_after = None
            if exc.headers and exc.headers.get("Retry-After"):
                try:
                    retry_after = int(float(exc.headers["Retry-After"]) * 1000)
                except ValueError:
                    retry_after = None
            detail = exc.read().decode("utf-8", errors="replace")
            code = None
            try:
                payload = json.loads(detail)
                if isinstance(payload, dict):
                    code = payload.get("code") or payload.get("error")
                    detail = str(payload.get("message") or detail)
            except json.JSONDecodeError:
                pass
            raise SparkError(
                detail or exc.reason,
                http_status=exc.code,
                spark_code=str(code) if code else None,
                retry_after_ms=retry_after,
            ) from exc
        except urllib.error.URLError as exc:
            raise SparkError(str(exc.reason), http_status=503, spark_code="connection") from exc

    def _sse(self, method: str, path: str, *, body: dict[str, Any]) -> list[dict[str, Any]]:
        """Collect the whole stream as a list (offline / test convenience)."""
        return list(self._sse_stream(method, path, body=body))

    def _sse_stream(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any],
        cancel: threading.Event | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield SSE events **as they arrive** (design §16).

        This reads the response incrementally. Buffering the whole body first
        (the previous behaviour) made every "stream" a blob delivered after the
        full generation, so time-to-first-token was really time-to-completion.
        """
        data = json.dumps(body).encode("utf-8")
        headers = self._headers()
        headers["Accept"] = "text/event-stream, application/json"
        req = urllib.request.Request(
            urljoin(self.base_url, path),
            data=data,
            headers=headers,
            method=method,
        )
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout_s)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise SparkError(detail or exc.reason, http_status=exc.code) from exc
        except urllib.error.URLError as exc:
            raise SparkError(str(exc.reason), http_status=503, spark_code="connection") from exc

        with resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            if "application/json" in content_type:
                raw = resp.read().decode("utf-8")
                if raw.strip().startswith("{"):
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        # Non-SSE JSON response — one aggregated content event.
                        yield {
                            "request_id": parsed.get("request_id"),
                            "content": parsed.get("text") or parsed.get("content") or "",
                            "tokens": parsed.get("tokens", 0),
                        }
                return

            data_lines: list[str] = []
            for raw_line in resp:
                if cancel is not None and cancel.is_set():
                    return
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                if line:
                    if line.startswith("data:"):
                        data_lines.append(line[5:].strip())
                    continue
                # Blank line terminates an SSE block.
                event = _decode_sse_block(data_lines)
                data_lines = []
                if event is _SSE_DONE:
                    return
                if event is not None:
                    yield event  # type: ignore[misc]
            trailing = _decode_sse_block(data_lines)
            if trailing is not None and trailing is not _SSE_DONE:
                yield trailing  # type: ignore[misc]
