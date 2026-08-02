"""Product filter security tests."""

from __future__ import annotations

import pytest
from sil.analyze import analyze
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.intent import IntentDecision
from sil.dto.request import BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import SessionContext
from sil.errors import ValidationError


def _plan_for(product: str, intent: str = "tool_turn"):
    req = analyze(
        IngressEnvelope(
            message="draft an email",
            locale="en",
            conversation_id="c",
            attachments=(),
            ui_surface="email",
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        SessionContext("t", product, "u", ("chat:write",)),  # type: ignore[arg-type]
    )
    decision = IntentDecision(
        intent=intent,  # type: ignore[arg-type]
        confidence=0.95,
        evidence_tags=("test",),
        web_hint=False,
        ground_hint=False,
        source="rules",
    )
    return plan_capabilities(decision, req, registry=CapabilityRegistry.load())


def test_edu_cannot_get_mint_email() -> None:
    plan = _plan_for("education")
    assert "mint_email" not in plan.capability_ids
    assert "mint_email" in plan.forbidden_removed
    assert "spark.generate" in plan.capability_ids
    assert plan.constraints.moat_required is False


def test_corporate_tool_turn_keeps_mint_email() -> None:
    plan = _plan_for("corporate")
    assert "mint_email" in plan.capability_ids
    assert plan.constraints.moat_required is True


def test_factory_cannot_get_mint_email() -> None:
    plan = _plan_for("factory")
    assert "mint_email" not in plan.capability_ids
    assert "mint_email" in plan.forbidden_removed


def test_product_allows_helper() -> None:
    reg = CapabilityRegistry.load()
    assert reg.product_allows("corporate", "mint_email") is True
    assert reg.product_allows("education", "mint_email") is False
    with pytest.raises(ValidationError):
        reg.product_allows("corporate", "nope")
