"""HTTP classify handler — security fail-closed (SIL-ISSUE-003 class).

Library `classify()` remains available in-process for Core. This HTTP surface
requires a shared service token and rejects digest smuggling / unbound sessions.

Core reverse-proxy mounting is deferred to M5; this module is the contract.
"""

from __future__ import annotations

import hmac
import json
import os
from collections.abc import Mapping
from typing import Any

from sil.analyze import analyze
from sil.dto.request import (
    AttachmentInput,
    BudgetHints,
    IngressEnvelope,
    ModeFlags,
)
from sil.dto.run import RunState
from sil.dto.session import SessionContext
from sil.errors import ValidationError
from sil.intent.classifier import classify
from sil.intent.sanitize import assert_no_digest_fields, decision_to_public_dict
from sil.intent.taxonomy import FORBIDDEN_DIGEST_KEYS
from sil.ports.runstore import RunStorePort
from sil.ports.spark import SparkClassifyPort


def intel_token() -> str | None:
    raw = os.environ.get("SIL_INTEL_TOKEN", "").strip()
    return raw or None


def authorize_intel(auth_header: str | None) -> None:
    """Fail-closed service auth. Missing SIL_INTEL_TOKEN → reject all HTTP calls."""
    expected = intel_token()
    if expected is None:
        raise ValidationError(
            "sil.auth.not_configured",
            "SIL_INTEL_TOKEN is not configured; HTTP classify is disabled",
            field="authorization",
        )
    if not auth_header or not auth_header.lower().startswith("bearer "):
        raise ValidationError(
            "sil.auth.missing",
            "Authorization Bearer token required",
            field="authorization",
        )
    provided = auth_header.split(" ", 1)[1].strip()
    if not hmac.compare_digest(provided, expected):
        raise ValidationError(
            "sil.auth.denied",
            "invalid service token",
            field="authorization",
        )


def handle_classify(
    body: Mapping[str, Any],
    *,
    auth_header: str | None,
    spark: SparkClassifyPort | None = None,
) -> tuple[int, dict[str, object]]:
    """Process POST /intel/v1/classify style body → (status, jsonable)."""
    try:
        authorize_intel(auth_header)
        assert_no_digest_fields(body, where="classify_request")
        _reject_nested_digests(body)

        session = _session_from_body(body.get("session"))
        # Claim binding: body session fields must be non-empty trusted context.
        # Full JWT claim binding lands when Core proxies (M5); here we refuse
        # empty/forged-empty contexts.
        if not session.tenant_id or not session.user_id:
            raise ValidationError(
                "sil.auth.unbound_session",
                "session tenant_id and user_id are required",
                field="session",
            )

        if "analyzed" in body:
            raise ValidationError(
                "sil.intent.reject_preanalyzed",
                "pre-built AnalyzedRequest in body is not accepted over HTTP; "
                "send ingress+session only",
                field="analyzed",
            )

        ingress = _ingress_from_body(body.get("ingress"))
        analyzed = analyze(ingress, session)
        decision = classify(analyzed, spark=spark)
        return 200, {"ok": True, "decision": decision_to_public_dict(decision)}
    except ValidationError as exc:
        status = 401 if exc.code.startswith("sil.auth.") else 400
        return status, {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }


def require_run_ns() -> bool:
    """When set, run lookups must carry tenant_id + product (fail-closed)."""
    raw = (os.environ.get("SIL_REQUIRE_RUN_NS", "") or "").strip().lower()
    return raw not in {"", "0", "false", "no", "off"}


def resolve_run_for_ns(
    store: RunStorePort,
    run_id: str,
    *,
    tenant_id: str | None,
    product: str | None,
) -> RunState:
    """Fetch a run, enforcing tenant×product when the caller supplies it.

    The service token authenticates Core, not a tenant — so it alone must not
    scope a run. A namespace mismatch is reported as not-found rather than
    forbidden, so run existence does not leak across the Edu⟂Corp wall.

    Namespace is optional by default because Core is the only caller today and
    does its own claim binding; ``SIL_REQUIRE_RUN_NS=1`` makes it mandatory once
    Core sends the headers.
    """
    ns_supplied = bool((tenant_id or "").strip() and (product or "").strip())
    if not ns_supplied and require_run_ns():
        raise ValidationError(
            "sil.auth.unbound_run_ns",
            "tenant_id and product are required for run lookup",
            field="session",
        )
    state = store.get(run_id)
    if state is None:
        raise ValidationError("sil.run.not_found", "run not found", field="run_id")
    if ns_supplied and (state.tenant_id != tenant_id or state.product != product):
        raise ValidationError("sil.run.not_found", "run not found", field="run_id")
    return state


def _reject_nested_digests(obj: object) -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if str(k).lower() in FORBIDDEN_DIGEST_KEYS or "digest" in str(k).lower():
                raise ValidationError(
                    "sil.intent.digest_forbidden",
                    f"digest-related field {k!r} forbidden",
                    field=str(k),
                )
            _reject_nested_digests(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _reject_nested_digests(item)


def _session_from_body(raw: object) -> SessionContext:
    if not isinstance(raw, dict):
        raise ValidationError(
            "sil.session.invalid_type",
            "session must be an object",
            field="session",
        )
    assert_no_digest_fields(raw, where="session")
    product = raw.get("product")
    if product not in {"corporate", "education", "factory"}:
        raise ValidationError(
            "sil.session.invalid_product",
            "product missing or invalid",
            field="product",
        )
    scopes = raw.get("auth_scopes", [])
    if not isinstance(scopes, list):
        raise ValidationError(
            "sil.session.invalid_scopes",
            "auth_scopes must be a list",
            field="auth_scopes",
        )
    return SessionContext(
        tenant_id=str(raw.get("tenant_id", "")).strip(),
        product=product,
        user_id=str(raw.get("user_id", "")).strip(),
        auth_scopes=tuple(str(s) for s in scopes),
    )


def _ingress_from_body(raw: object) -> IngressEnvelope:
    if not isinstance(raw, dict):
        raise ValidationError(
            "sil.ingress.invalid_type",
            "ingress must be an object",
            field="ingress",
        )
    assert_no_digest_fields(raw, where="ingress")
    atts_raw = raw.get("attachments", [])
    if not isinstance(atts_raw, list):
        raise ValidationError(
            "sil.ingress.invalid_attachments",
            "attachments must be a list",
            field="attachments",
        )
    attachments: list[AttachmentInput] = []
    for item in atts_raw:
        if not isinstance(item, dict):
            raise ValidationError(
                "sil.attachment.invalid_type",
                "attachment must be an object",
                field="attachments",
            )
        size = item.get("size", 0)
        if isinstance(size, bool) or not isinstance(size, int):
            raise ValidationError(
                "sil.attachment.invalid_size",
                "attachment size must be an int",
                field="attachments",
            )
        attachments.append(
            AttachmentInput(
                mime_type=str(item.get("mime_type", "")),
                size=size,
                doc_id=item.get("doc_id")
                if item.get("doc_id") is None
                else str(item.get("doc_id")),
            )
        )
    flags = raw.get("mode_flags") or {}
    if not isinstance(flags, dict):
        raise ValidationError(
            "sil.ingress.invalid_mode_flags",
            "mode_flags must be an object",
            field="mode_flags",
        )
    budget = raw.get("budget_hints") or {}
    if not isinstance(budget, dict):
        raise ValidationError(
            "sil.ingress.invalid_budget_hints",
            "budget_hints must be an object",
            field="budget_hints",
        )
    message = raw.get("message", "")
    if not isinstance(message, str):
        raise ValidationError(
            "sil.ingress.invalid_message",
            "message must be a string",
            field="message",
        )
    ui_surface = raw.get("ui_surface", "")
    if not isinstance(ui_surface, str):
        raise ValidationError(
            "sil.ingress.missing_ui_surface",
            "ui_surface must be a string",
            field="ui_surface",
        )
    return IngressEnvelope(
        message=message,
        locale=raw.get("locale") if isinstance(raw.get("locale"), (str, type(None))) else None,
        conversation_id=raw.get("conversation_id"),
        attachments=tuple(attachments),
        ui_surface=ui_surface,
        mode_flags=ModeFlags(
            web_enabled=flags.get("web_enabled")
            if isinstance(flags.get("web_enabled"), (bool, type(None)))
            else None,
            ground_enabled=flags.get("ground_enabled")
            if isinstance(flags.get("ground_enabled"), (bool, type(None)))
            else None,
        ),
        budget_hints=BudgetHints(
            max_tokens=budget.get("max_tokens")
            if isinstance(budget.get("max_tokens"), (int, type(None)))
            and not isinstance(budget.get("max_tokens"), bool)
            else None,
            latency_ms=budget.get("latency_ms")
            if isinstance(budget.get("latency_ms"), (int, type(None)))
            and not isinstance(budget.get("latency_ms"), bool)
            else None,
        ),
        prior_summary_pointer=raw.get("prior_summary_pointer"),
    )


def dumps_response(status: int, payload: dict[str, object]) -> bytes:
    del status
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
