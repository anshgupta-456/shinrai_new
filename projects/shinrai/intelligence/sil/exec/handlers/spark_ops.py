"""Spark generate / embed / rerank / ocr handlers."""

from __future__ import annotations

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.spark_client.types import SparkError, SparkRequestMeta


def _key(ctx: HandlerContext) -> str:
    return ctx.node.idempotency_key_template.format(run_id=ctx.run_id)


def handle_spark_embed(ctx: HandlerContext) -> NodeResult:
    assert ctx.spark is not None
    text = str(ctx.node.inputs.get("text") or _upstream_text(ctx) or "")
    alias = str(ctx.node.inputs.get("model_alias") or "embed")
    meta = SparkRequestMeta(alias=alias, idempotency_key=_key(ctx), cancel_token=ctx.cancel_token)
    result = ctx.spark.embed(text, meta)
    ctx.state.spark_request_ids.append(result.request_id)
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "request_id": result.request_id,
            "dimensions": result.dimensions,
            "embeddings": [list(v) for v in result.embeddings],
            "tokens": result.tokens,
        },
        error=None,
        attempts=1,
        idempotency_key=meta.idempotency_key,
    )


def handle_spark_rerank(ctx: HandlerContext) -> NodeResult:
    assert ctx.spark is not None
    query = str(ctx.node.inputs.get("query") or _upstream_text(ctx) or "")
    passages = ctx.node.inputs.get("passages") or ctx.node.inputs.get("documents") or []
    if not isinstance(passages, list):
        passages = []
    passages_s = [str(p) for p in passages]
    if not passages_s:
        # From prior search output
        for out in ctx.node_outputs.values():
            chunks = out.get("chunks")
            if isinstance(chunks, list):
                passages_s = [
                    str(c.get("text", c)) if isinstance(c, dict) else str(c)
                    for c in chunks
                ]
                break
    alias = str(ctx.node.inputs.get("model_alias") or "rerank")
    meta = SparkRequestMeta(alias=alias, idempotency_key=_key(ctx), cancel_token=ctx.cancel_token)
    result = ctx.spark.rerank(query, passages_s, meta)
    ctx.state.spark_request_ids.append(result.request_id)
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "request_id": result.request_id,
            "results": [{"index": h.index, "score": h.score} for h in result.results],
            "tokens": result.tokens,
        },
        error=None,
        attempts=1,
        idempotency_key=meta.idempotency_key,
    )


def handle_spark_generate(ctx: HandlerContext) -> NodeResult:
    assert ctx.spark is not None
    prompt = str(ctx.node.inputs.get("prompt") or _upstream_text(ctx) or "")
    alias = str(ctx.node.inputs.get("model_alias") or "genius")
    max_tokens = ctx.node.budget.max_tokens or 512
    meta = SparkRequestMeta(alias=alias, idempotency_key=_key(ctx), cancel_token=ctx.cancel_token)
    try:
        result = ctx.spark.generate(prompt, meta, max_tokens=max_tokens)
    except SparkError as exc:
        mid = bool(getattr(exc, "spark_code", None) == "generate_mid_stream")
        return NodeResult(
            node_id=ctx.node.node_id,
            status="failed",
            output={"mid_stream": mid, "request_id": exc.request_id},
            error=str(exc),
            attempts=1,
            idempotency_key=meta.idempotency_key,
        )
    ctx.state.spark_request_ids.append(result.request_id)
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "request_id": result.request_id,
            "text": result.text,
            "tokens": result.tokens,
            "model_alias": result.model_alias,
        },
        error=None,
        attempts=1,
        idempotency_key=meta.idempotency_key,
    )


def handle_spark_ocr(ctx: HandlerContext) -> NodeResult:
    assert ctx.spark is not None
    alias = str(ctx.node.inputs.get("model_alias") or "spark_ocr")
    meta = SparkRequestMeta(alias=alias, idempotency_key=_key(ctx), cancel_token=ctx.cancel_token)
    payload = {k: v for k, v in ctx.node.inputs.items() if k != "model_alias"}
    result = ctx.spark.ocr(payload, meta)
    ctx.state.spark_request_ids.append(result.request_id)
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={"request_id": result.request_id, "text": result.text, "tokens": result.tokens},
        error=None,
        attempts=1,
        idempotency_key=meta.idempotency_key,
    )


def _upstream_text(ctx: HandlerContext) -> str:
    # Prefer latest assemble/generate text.
    for dep in ctx.node.deps:
        out = ctx.node_outputs.get(dep) or {}
        for key in ("text", "prompt", "message", "content"):
            if isinstance(out.get(key), str) and out[key]:
                return str(out[key])
    return ""
