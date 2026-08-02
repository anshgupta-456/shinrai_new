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
    """Call Unlimited-OCR (multipart ``file``) or legacy JSON endpoints.

    Product Unlimited-OCR speaks ``POST /v1/parse`` with multipart ``file`` (same as Core
    ingest). JSON is retained only when the payload has no bytes and no fixture — some
    stubs accept it; real Unlimited-OCR does not.
    """
    fixture = (os.environ.get("SIL_PRODUCT_OCR_FIXTURE") or "").strip()
    file_path = str(payload.get("file_path") or payload.get("path") or "").strip() or fixture
    raw: bytes | None = None
    filename = "upload.bin"
    if isinstance(payload.get("file_bytes"), (bytes, bytearray)):
        raw = bytes(payload["file_bytes"])
        filename = str(payload.get("filename") or "upload.bin")
    elif file_path:
        from pathlib import Path

        path = Path(file_path)
        if not path.is_file():
            raise RuntimeError(f"product OCR fixture missing: {file_path}")
        raw = path.read_bytes()
        filename = path.name

    if raw is not None:
        return _call_product_ocr_multipart(endpoint, raw, filename)

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180.0) as resp:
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


def _call_product_ocr_multipart(
    endpoint: str, raw: bytes, filename: str
) -> tuple[str, dict[str, Any]]:
    import mimetypes
    import uuid

    boundary = f"----silocr{uuid.uuid4().hex}"
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {ctype}\r\n"
        f"\r\n"
    ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180.0) as resp:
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
