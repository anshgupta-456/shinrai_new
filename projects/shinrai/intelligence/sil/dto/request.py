"""Immutable request DTOs for SIL L1 (P4-M1).

Field set follows docs/implementation/spark-phase4-implementation-spec.md §P4-M1
and design §3.1. No invented cross-process identity fields (request_id / timestamps
are NOT defined on AnalyzedRequest in the architecture — see progress notes).
"""

from __future__ import annotations

from dataclasses import dataclass

from sil.dto.session import SessionContext


@dataclass(frozen=True, slots=True)
class AttachmentInput:
    """Raw attachment on the ingress envelope (pre-normalize)."""

    mime_type: str
    size: int
    doc_id: str | None = None


@dataclass(frozen=True, slots=True)
class AttachmentFeature:
    """Normalized attachment feature (spec: mime_family, size, doc_id?)."""

    mime_family: str
    size: int
    doc_id: str | None = None


@dataclass(frozen=True, slots=True)
class ModeFlags:
    """Explicit UI/composer mode flags only — never inferred intents.

    Spec/design name these only as \"explicit mode flags\". Names below are the
    product composer flags that Core already passes on chat turns (not classifier
    outputs).
    """

    web_enabled: bool | None = None
    ground_enabled: bool | None = None


@dataclass(frozen=True, slots=True)
class BudgetHints:
    """Optional budget hints from ingress (not capability planning)."""

    max_tokens: int | None = None
    latency_ms: int | None = None


@dataclass(frozen=True, slots=True)
class IngressEnvelope:
    """Product ingress envelope (L0 → L1).

    Spec fields: message, locale, conversation_id, attachments[], ui_surface,
    explicit mode flags, budget hints. prior_summary_pointer is carried so the
    analyzer can record it as a feature (design §3.1).
    """

    message: str
    locale: str | None
    conversation_id: str | None
    attachments: tuple[AttachmentInput, ...]
    ui_surface: str
    mode_flags: ModeFlags
    budget_hints: BudgetHints
    prior_summary_pointer: str | None = None


@dataclass(frozen=True, slots=True)
class AnalyzedFeatures:
    """Feature bag on AnalyzedRequest (design §3.1 / spec §8)."""

    has_attachment: bool
    mime_family: str | None
    query_length: int
    mode_flags: ModeFlags
    prior_summary_pointer: str | None
    budget_hints: BudgetHints
    attachments: tuple[AttachmentFeature, ...]
    ui_surface: str
    locale: str
    conversation_id: str | None


@dataclass(frozen=True, slots=True)
class AnalyzedRequest:
    """Immutable L1 request model. No intent, digests, or routing decisions."""

    session: SessionContext
    message: str
    features: AnalyzedFeatures
