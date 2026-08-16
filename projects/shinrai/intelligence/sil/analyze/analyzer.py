"""Request Analyzer — normalize ingress → immutable AnalyzedRequest.

Responsibilities (design §3.1 / spec P4-M1): validate, normalize fields,
extract features, identify source (ui_surface + session), normalize
attachments/options (mode flags + budget hints).

Non-responsibilities: intent, planning, routing, LLM, retrieval, Spark,
GBrain, Factory, MOAT, MCP, Hermes.
"""

from __future__ import annotations

from sil.analyze.features import extract_attachment_features, primary_mime_family
from sil.analyze.validators import (
    normalize_locale,
    normalize_message,
    normalize_ui_surface,
    validate_ingress_envelope,
    validate_session_context,
)
from sil.dto.request import (
    AnalyzedFeatures,
    AnalyzedRequest,
    BudgetHints,
    IngressEnvelope,
    ModeFlags,
)
from sil.dto.session import SessionContext


def analyze(ingress: IngressEnvelope, session: SessionContext) -> AnalyzedRequest:
    """Normalize product ingress into an immutable AnalyzedRequest.

    Fail-closed: any validation error aborts with no partial result.
    Pure/deterministic for identical ingress+session inputs.
    """
    validate_session_context(session)
    validate_ingress_envelope(ingress)

    message = normalize_message(ingress.message)
    locale = normalize_locale(ingress.locale)
    ui_surface = normalize_ui_surface(ingress.ui_surface)
    attachment_features = extract_attachment_features(ingress.attachments)
    mode_flags = ModeFlags(
        web_enabled=ingress.mode_flags.web_enabled,
        ground_enabled=ingress.mode_flags.ground_enabled,
    )
    budget_hints = BudgetHints(
        max_tokens=ingress.budget_hints.max_tokens,
        latency_ms=ingress.budget_hints.latency_ms,
    )
    conversation_id = ingress.conversation_id.strip() if ingress.conversation_id else None
    prior = ingress.prior_summary_pointer.strip() if ingress.prior_summary_pointer else None

    features = AnalyzedFeatures(
        has_attachment=len(attachment_features) > 0,
        mime_family=primary_mime_family(attachment_features),
        query_length=len(message),
        mode_flags=mode_flags,
        prior_summary_pointer=prior,
        budget_hints=budget_hints,
        attachments=attachment_features,
        ui_surface=ui_surface,
        locale=locale,
        conversation_id=conversation_id,
    )

    # Re-freeze session with normalized product/ids (strip whitespace only).
    normalized_session = SessionContext(
        tenant_id=session.tenant_id.strip(),
        product=session.product,
        user_id=session.user_id.strip(),
        auth_scopes=tuple(s.strip() for s in session.auth_scopes),
    )

    return AnalyzedRequest(
        session=normalized_session,
        message=message,
        features=features,
    )
