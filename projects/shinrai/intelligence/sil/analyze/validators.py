"""Fail-closed validators for SIL L1."""

from __future__ import annotations

import os
from typing import Final

from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import Product, SessionContext
from sil.errors import ConfigError, ValidationError

_ALLOWED_PRODUCTS: Final[frozenset[str]] = frozenset({"corporate", "education", "factory"})
_ALLOWED_LOCALES: Final[frozenset[str]] = frozenset({"en", "ja"})
_ALLOWED_UI_SURFACES: Final[frozenset[str]] = frozenset(
    {
        "assistant",
        "email",
        "calendar",
        "files",
        "brain",
        "meetings",
        "approvals",
        "search",
        "grading",
        "exams",
        "factory",
        "ocr",
        "doc",
        "chat",
        "unknown",
    }
)


def max_attachment_bytes() -> int:
    raw = os.environ.get("SIL_MAX_ATTACHMENT_BYTES", "52428800")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(
            "sil.config.bad_max_attachment_bytes",
            f"SIL_MAX_ATTACHMENT_BYTES must be an int, got {raw!r}",
        ) from exc
    if value < 0:
        raise ConfigError(
            "sil.config.bad_max_attachment_bytes",
            "SIL_MAX_ATTACHMENT_BYTES must be >= 0",
        )
    return value


def default_locale() -> str:
    """SIL_DEFAULT_LOCALE — used only when ingress locale is missing/blank."""
    raw = os.environ.get("SIL_DEFAULT_LOCALE", "en").strip().lower()
    if raw not in _ALLOWED_LOCALES:
        raise ConfigError(
            "sil.config.bad_default_locale",
            f"SIL_DEFAULT_LOCALE must be en|ja, got {raw!r}",
        )
    return raw


def validate_session_context(session: SessionContext) -> None:
    if not isinstance(session, SessionContext):
        raise ValidationError(
            "sil.session.invalid_type",
            "session must be a SessionContext",
            field="session",
        )
    if not _nonempty_str(session.tenant_id):
        raise ValidationError(
            "sil.session.missing_tenant",
            "tenant_id is required",
            field="tenant_id",
        )
    if not _nonempty_str(session.user_id):
        raise ValidationError(
            "sil.session.missing_user",
            "user_id is required",
            field="user_id",
        )
    if session.product not in _ALLOWED_PRODUCTS:
        raise ValidationError(
            "sil.session.invalid_product",
            f"product must be one of {sorted(_ALLOWED_PRODUCTS)}",
            field="product",
        )
    if not isinstance(session.auth_scopes, tuple):
        raise ValidationError(
            "sil.session.invalid_scopes",
            "auth_scopes must be a tuple of strings",
            field="auth_scopes",
        )
    for i, scope in enumerate(session.auth_scopes):
        if not isinstance(scope, str) or not scope.strip():
            raise ValidationError(
                "sil.session.invalid_scope",
                f"auth_scopes[{i}] must be a non-empty string",
                field="auth_scopes",
            )


def validate_ingress_envelope(ingress: IngressEnvelope) -> None:
    if not isinstance(ingress, IngressEnvelope):
        raise ValidationError(
            "sil.ingress.invalid_type",
            "ingress must be an IngressEnvelope",
            field="ingress",
        )
    if not isinstance(ingress.message, str):
        raise ValidationError(
            "sil.ingress.invalid_message",
            "message must be a string",
            field="message",
        )
    if not isinstance(ingress.ui_surface, str) or not ingress.ui_surface.strip():
        raise ValidationError(
            "sil.ingress.missing_ui_surface",
            "ui_surface is required",
            field="ui_surface",
        )
    surface = ingress.ui_surface.strip().lower()
    if surface not in _ALLOWED_UI_SURFACES:
        raise ValidationError(
            "sil.ingress.invalid_ui_surface",
            f"ui_surface {ingress.ui_surface!r} is not allowed",
            field="ui_surface",
        )
    if ingress.locale is not None and not isinstance(ingress.locale, str):
        raise ValidationError(
            "sil.ingress.invalid_locale",
            "locale must be a string or None",
            field="locale",
        )
    if ingress.conversation_id is not None and (
        not isinstance(ingress.conversation_id, str) or not ingress.conversation_id.strip()
    ):
        raise ValidationError(
            "sil.ingress.invalid_conversation_id",
            "conversation_id must be a non-empty string when set",
            field="conversation_id",
        )
    if ingress.prior_summary_pointer is not None and (
        not isinstance(ingress.prior_summary_pointer, str)
        or not ingress.prior_summary_pointer.strip()
    ):
        raise ValidationError(
            "sil.ingress.invalid_prior_summary_pointer",
            "prior_summary_pointer must be a non-empty string when set",
            field="prior_summary_pointer",
        )
    if not isinstance(ingress.attachments, tuple):
        raise ValidationError(
            "sil.ingress.invalid_attachments",
            "attachments must be a tuple",
            field="attachments",
        )
    if not isinstance(ingress.mode_flags, ModeFlags):
        raise ValidationError(
            "sil.ingress.invalid_mode_flags",
            "mode_flags must be a ModeFlags",
            field="mode_flags",
        )
    if not isinstance(ingress.budget_hints, BudgetHints):
        raise ValidationError(
            "sil.ingress.invalid_budget_hints",
            "budget_hints must be a BudgetHints",
            field="budget_hints",
        )
    _validate_budget_hints(ingress.budget_hints)
    limit = max_attachment_bytes()
    for i, att in enumerate(ingress.attachments):
        _validate_attachment_input(att, index=i, limit=limit)


def normalize_locale(raw: str | None) -> str:
    if raw is None or not str(raw).strip():
        return default_locale()
    value = str(raw).strip().lower()
    if value in {"en", "en-us", "en_gb", "english"}:
        return "en"
    if value in {"ja", "ja-jp", "jp", "japanese", "日本語"}:
        return "ja"
    raise ValidationError(
        "sil.ingress.unsupported_locale",
        f"locale must normalize to en|ja, got {raw!r}",
        field="locale",
    )


def normalize_ui_surface(raw: str) -> str:
    return raw.strip().lower()


def normalize_message(raw: str) -> str:
    # Preserve content; only strip outer BOM/whitespace extremes for stability.
    return raw.replace("\ufeff", "").strip()


def as_product(value: object) -> Product:
    if not isinstance(value, str) or value not in _ALLOWED_PRODUCTS:
        raise ValidationError(
            "sil.session.invalid_product",
            f"product must be one of {sorted(_ALLOWED_PRODUCTS)}",
            field="product",
        )
    return value  # type: ignore[return-value]


def _validate_attachment_input(att: AttachmentInput, *, index: int, limit: int) -> None:
    if not isinstance(att, AttachmentInput):
        raise ValidationError(
            "sil.attachment.invalid_type",
            f"attachments[{index}] must be an AttachmentInput",
            field="attachments",
        )
    if not isinstance(att.mime_type, str) or not att.mime_type.strip():
        raise ValidationError(
            "sil.attachment.missing_mime",
            f"attachments[{index}].mime_type is required",
            field="attachments",
        )
    if "/" not in att.mime_type.strip():
        raise ValidationError(
            "sil.attachment.invalid_mime",
            f"attachments[{index}].mime_type must be type/subtype",
            field="attachments",
        )
    if not isinstance(att.size, int) or isinstance(att.size, bool) or att.size < 0:
        raise ValidationError(
            "sil.attachment.invalid_size",
            f"attachments[{index}].size must be a non-negative int",
            field="attachments",
        )
    if att.size > limit:
        raise ValidationError(
            "sil.attachment.too_large",
            f"attachments[{index}].size {att.size} exceeds SIL_MAX_ATTACHMENT_BYTES={limit}",
            field="attachments",
        )
    if att.doc_id is not None and (not isinstance(att.doc_id, str) or not att.doc_id.strip()):
        raise ValidationError(
            "sil.attachment.invalid_doc_id",
            f"attachments[{index}].doc_id must be a non-empty string when set",
            field="attachments",
        )


def _validate_budget_hints(hints: BudgetHints) -> None:
    if hints.max_tokens is not None and (
        not isinstance(hints.max_tokens, int)
        or isinstance(hints.max_tokens, bool)
        or hints.max_tokens < 0
    ):
        raise ValidationError(
            "sil.budget.invalid_max_tokens",
            "budget_hints.max_tokens must be a non-negative int",
            field="budget_hints",
        )
    if hints.latency_ms is not None and (
        not isinstance(hints.latency_ms, int)
        or isinstance(hints.latency_ms, bool)
        or hints.latency_ms < 0
    ):
        raise ValidationError(
            "sil.budget.invalid_latency_ms",
            "budget_hints.latency_ms must be a non-negative int",
            field="budget_hints",
        )


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())
