"""Helpers to load golden JSON envelopes into typed DTOs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sil.dto.request import (
    AttachmentInput,
    BudgetHints,
    IngressEnvelope,
    ModeFlags,
)
from sil.dto.session import SessionContext
from sil.errors import ValidationError

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name: str) -> tuple[IngressEnvelope, SessionContext]:
    path = FIXTURES / name
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(
            "sil.fixture.malformed_json",
            f"fixture {name} is not valid JSON: {exc}",
        ) from exc
    return envelope_from_mapping(raw), session_from_mapping(raw.get("session"))


def session_from_mapping(raw: Any) -> SessionContext:
    if not isinstance(raw, dict):
        raise ValidationError(
            "sil.session.invalid_type",
            "session must be an object",
            field="session",
        )
    scopes = raw.get("auth_scopes", [])
    if not isinstance(scopes, list):
        raise ValidationError(
            "sil.session.invalid_scopes",
            "auth_scopes must be a list",
            field="auth_scopes",
        )
    product = raw.get("product")
    if product not in {"corporate", "education", "factory"}:
        raise ValidationError(
            "sil.session.invalid_product",
            "product missing or invalid",
            field="product",
        )
    return SessionContext(
        tenant_id=str(raw.get("tenant_id", "")),
        product=product,
        user_id=str(raw.get("user_id", "")),
        auth_scopes=tuple(str(s) for s in scopes),
    )


def envelope_from_mapping(raw: Any) -> IngressEnvelope:
    if not isinstance(raw, dict):
        raise ValidationError(
            "sil.ingress.invalid_type",
            "root must be an object",
            field="ingress",
        )
    ingress = raw.get("ingress", raw)
    if not isinstance(ingress, dict):
        raise ValidationError(
            "sil.ingress.invalid_type",
            "ingress must be an object",
            field="ingress",
        )
    atts_raw = ingress.get("attachments", [])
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
                doc_id=item.get("doc_id"),
            )
        )
    flags_raw = ingress.get("mode_flags") or {}
    if not isinstance(flags_raw, dict):
        raise ValidationError(
            "sil.ingress.invalid_mode_flags",
            "mode_flags must be an object",
            field="mode_flags",
        )
    budget_raw = ingress.get("budget_hints") or {}
    if not isinstance(budget_raw, dict):
        raise ValidationError(
            "sil.ingress.invalid_budget_hints",
            "budget_hints must be an object",
            field="budget_hints",
        )
    message = ingress.get("message", "")
    if not isinstance(message, str):
        raise ValidationError(
            "sil.ingress.invalid_message",
            "message must be a string",
            field="message",
        )
    ui_surface = ingress.get("ui_surface", "")
    if not isinstance(ui_surface, str):
        raise ValidationError(
            "sil.ingress.missing_ui_surface",
            "ui_surface must be a string",
            field="ui_surface",
        )
    locale = ingress.get("locale")
    if locale is not None and not isinstance(locale, str):
        raise ValidationError(
            "sil.ingress.invalid_locale",
            "locale must be a string or null",
            field="locale",
        )
    return IngressEnvelope(
        message=message,
        locale=locale,
        conversation_id=ingress.get("conversation_id"),
        attachments=tuple(attachments),
        ui_surface=ui_surface,
        mode_flags=ModeFlags(
            web_enabled=flags_raw.get("web_enabled"),
            ground_enabled=flags_raw.get("ground_enabled"),
        ),
        budget_hints=BudgetHints(
            max_tokens=budget_raw.get("max_tokens"),
            latency_ms=budget_raw.get("latency_ms"),
        ),
        prior_summary_pointer=ingress.get("prior_summary_pointer"),
    )
