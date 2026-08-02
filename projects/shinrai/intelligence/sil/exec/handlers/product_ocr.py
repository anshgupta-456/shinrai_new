"""product.ocr handler — Unlimited-OCR / ingest lane (≠ Spark OCR) (P4-M10)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.observability.metrics import get_metrics


def handle_product_ocr(ctx: HandlerContext) -> NodeResult:
    """
    Product OCR via SIL_PRODUCT_OCR_URL when set.
    Stub path is honest (product_ocr_stub degrade) — never claim Spark OCR equivalence.
    """
    endpoint = os.environ.get("SIL_PRODUCT_OCR_URL", "").strip()
    payload = {
        k: v
        for k, v in ctx.node.inputs.items()
        if k not in {"model_alias"}
    }
    # Carry upstream attachment hints
    for dep in ctx.node.deps:
        prev = ctx.node_outputs.get(dep) or {}
        if "attachments" in prev and "attachments" not in payload:
            payload["attachments"] = prev["attachments"]

    if not endpoint:
        flag = "product_ocr_stub"
        if flag not in ctx.state.degraded_flags:
            ctx.state.degraded_flags.append(flag)
            ctx.store.append_event(ctx.run_id, {"type": "degraded", "reason": flag})
            get_metrics().inc_degraded(reason=flag)
        return NodeResult(
            node_id=ctx.node.node_id,
            status="completed",
            output={
                "text": "",
                "provider": "product.ocr",
                "stub": True,
                "not_spark_ocr": True,
            },
            error=None,
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )

    try:
        text, meta = _call_product_ocr(endpoint, payload)
    except Exception as exc:
        flag = "product_ocr_down"
        if flag not in ctx.state.degraded_flags:
            ctx.state.degraded_flags.append(flag)
            ctx.store.append_event(ctx.run_id, {"type": "degraded", "reason": flag})
            get_metrics().inc_degraded(reason=flag)
        return NodeResult(
            node_id=ctx.node.node_id,
            status="completed",
            output={
                "text": "",
                "provider": "product.ocr",
                "error": str(exc),
                "not_spark_ocr": True,
            },
            error=None,
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "text": text,
            "provider": "product.ocr",
            "meta": meta,
            "not_spark_ocr": True,
            "stub": False,
        },
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )


def _call_product_ocr(endpoint: str, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60.0) as resp:
            parsed = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"product OCR HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"product OCR connection: {exc.reason}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("product OCR returned non-object")
    text = str(parsed.get("text") or parsed.get("markdown") or "")
    return text, {k: v for k, v in parsed.items() if k not in {"text", "markdown"}}
