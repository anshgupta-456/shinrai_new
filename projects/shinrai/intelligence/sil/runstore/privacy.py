"""Durable payload sanitization (P5-M1 / OAD-P5-4 Ruled A)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from sil.config import DurablePayloadMode
from sil.dto.run import NodeResult

# Keys that must never land in *durable* store under metadata/redacted modes.
# Hot working set may still hold them for live DAG execution.
BODY_KEYS: frozenset[str] = frozenset(
    {
        "prompt",
        "message",
        "text",
        "body",
        "content",
        "completion",
        "messages",
        "chunks",
        "pages",
        "transcript",
        "raw",
    }
)

# Scalar / structural keys safe to keep on node outputs in metadata mode.
METADATA_OUTPUT_ALLOWLIST: frozenset[str] = frozenset(
    {
        "status",
        "ok",
        "error",
        "code",
        "alias",
        "model_alias",
        "digest",
        "hash",
        "sha256",
        "count",
        "n",
        "length",
        "chars",
        "tokens",
        "token_count",
        "degraded",
        "degrade_alternate",
        "flags",
        "kind",
        "op",
        "node_id",
        "request_id",
        "spark_request_id",
        "recipe_id",
        "intent",
        "product",
        "tenant_id",
        "citations",
        "citation_count",
        "draft_id",
        "action_kind",
        "not_spark_ocr",
        "source",
        "confidence",
        "empty",
        "skipped",
        "reason",
    }
)

# Event top-level keys that may carry bodies.
EVENT_BODY_KEYS: frozenset[str] = BODY_KEYS


def sanitize_mapping(
    data: dict[str, Any],
    *,
    mode: DurablePayloadMode,
) -> dict[str, Any]:
    """Return a sanitized copy of ``data`` according to durable payload mode."""
    if mode == "full":
        return deepcopy(data)
    out: dict[str, Any] = {}
    for key, value in data.items():
        lk = key.lower()
        if lk in BODY_KEYS:
            if mode == "redacted":
                out[key] = _redact_value(value)
            # metadata: omit entirely
            continue
        if isinstance(value, dict):
            nested = sanitize_mapping(value, mode=mode)
            if nested or mode == "redacted":
                out[key] = nested
            continue
        if isinstance(value, list):
            sanitized_list = _sanitize_list(value, mode=mode)
            keep_list = (
                mode == "redacted"
                or lk in METADATA_OUTPUT_ALLOWLIST
                or _list_is_metadata_safe(sanitized_list)
            )
            if keep_list:
                out[key] = sanitized_list
            # else drop large/unknown lists in metadata mode
            continue
        # Scalars: keep if allowlisted or not a body key (already handled)
        if mode == "redacted" or lk in METADATA_OUTPUT_ALLOWLIST or _is_scalar_metadata(key, value):
            out[key] = value
    return out


def _is_scalar_metadata(key: str, value: Any) -> bool:
    """Keep short non-string scalars and short id-like strings."""
    if isinstance(value, (bool, int, float)) or value is None:
        return True
    if isinstance(value, str):
        # Short identifiers / digests only — never long prose.
        return len(value) <= 128 and "\n" not in value
    return False


def _list_is_metadata_safe(items: list[Any]) -> bool:
    return all(
        isinstance(x, (bool, int, float, str)) and (not isinstance(x, str) or len(x) <= 128)
        for x in items
    )


def _sanitize_list(items: list[Any], *, mode: DurablePayloadMode) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if isinstance(item, dict):
            out.append(sanitize_mapping(item, mode=mode))
        elif isinstance(item, list):
            out.append(_sanitize_list(item, mode=mode))
        elif mode == "redacted" and isinstance(item, str) and len(item) > 128:
            out.append(_redact_value(item))
        else:
            out.append(item)
    return out


def _redact_value(value: Any) -> str:
    if isinstance(value, str):
        return f"[redacted:{len(value)}]"
    if isinstance(value, list):
        return f"[redacted:list:{len(value)}]"
    if isinstance(value, dict):
        return f"[redacted:obj:{len(value)}]"
    return f"[redacted:{type(value).__name__}]"


def sanitize_node_result(result: NodeResult, *, mode: DurablePayloadMode) -> NodeResult:
    """Return a NodeResult with sanitized ``output`` (same identity fields)."""
    if mode == "full":
        return result
    return NodeResult(
        node_id=result.node_id,
        status=result.status,
        output=sanitize_mapping(dict(result.output), mode=mode),
        error=result.error,
        attempts=result.attempts,
        idempotency_key=result.idempotency_key,
    )


def sanitize_event(event: dict[str, object], *, mode: DurablePayloadMode) -> dict[str, object]:
    """Sanitize an event dict for durable append."""
    cleaned = sanitize_mapping(dict(event), mode=mode)
    return {str(k): v for k, v in cleaned.items()}


def dump_contains_body_keys(obj: Any) -> bool:
    """True if any banned body key appears anywhere in a dump structure."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in BODY_KEYS:
                return True
            if dump_contains_body_keys(v):
                return True
        return False
    if isinstance(obj, list):
        return any(dump_contains_body_keys(x) for x in obj)
    return False
